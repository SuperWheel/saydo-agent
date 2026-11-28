"""按北京时间扫描公共支付账期与低余额事件，持久化提醒，不接触资金。"""

from calendar import monthrange
from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, ForeignKey, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import clock
from ..cards import notice_card
from ..db import Base
from . import utility_provider as provider
from .common import fail, lock_user, previous_request, remember, require_module


class UtilityRule(Base):
    __tablename__ = "scene_utility_rules"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    scope_refs: Mapped[list] = mapped_column(JSON)
    trigger: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(16), default="active")
    version: Mapped[int] = mapped_column(default=1)
    module_version: Mapped[int]
    next_due_at: Mapped[datetime | None]
    low_meters: Mapped[list] = mapped_column(JSON, default=list)


class UtilityNotice(Base):
    __tablename__ = "scene_utility_notices"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    event_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    rule_id: Mapped[str] = mapped_column(ForeignKey("scene_utility_rules.id"), index=True)
    event: Mapped[dict] = mapped_column(JSON)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Monthly(Input):
    type: Literal["monthly"]
    day: int = Field(ge=1, le=31)


class LowBalance(Input):
    type: Literal["low_balance"]
    threshold_fen: int = Field(gt=0, le=100_000_000)
    scan_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")


Trigger = Annotated[Monthly | LowBalance, Field(discriminator="type")]


class CreateRule(Input):
    scope_refs: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, max_length=20)
    trigger: Trigger
    request_id: str = Field(min_length=1, max_length=128)


class UpdateRule(Input):
    expected_version: int = Field(ge=1)
    trigger: Trigger | None = None
    state: Literal["active", "paused"] | None = None


def _next(trigger, at):
    if trigger["type"] == "low_balance":
        slot = datetime.combine(at.date(), time.fromisoformat(trigger["scan_time"]))
        return slot if slot >= at else slot + timedelta(days=1)
    first = at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    def scheduled(month):
        return month.replace(day=min(trigger["day"], monthrange(month.year, month.month)[1]))
    slot = scheduled(first)
    return slot if slot >= at else scheduled((first + timedelta(days=32)).replace(day=1))


def _validate_scopes(uid, scopes, trigger):
    if len(set(scopes)) != len(scopes):
        fail(422, "DUPLICATE_SCOPE", "同一规则中的户号或表号不能重复")
    required_kind = "postpaid" if trigger["type"] == "monthly" else "prepaid"
    for ref in scopes:
        if provider.binding(uid, ref)["billing_type"] != required_kind:
            fail(422, "RULE_SCOPE_MISMATCH", "请为月度查账选择后付户，为低余额提醒选择预付表")


def view(rule):
    return {"rule_id": rule.id, "scope_refs": rule.scope_refs, "trigger": rule.trigger, "state": rule.state,
            "version": rule.version, "next_due_at": provider.iso(rule.next_due_at)}


def create(db, uid, body, module_version):
    original = body.model_dump(exclude={"request_id"})
    prior = previous_request(db, uid, "utility.rule.create", body.request_id, original)
    if prior is not None:
        return prior
    trigger = body.trigger.model_dump()
    _validate_scopes(uid, body.scope_refs, trigger)
    rule = UtilityRule(id="UR-" + uuid4().hex, user_id=uid,
                       scope_refs=body.scope_refs, trigger=trigger, module_version=module_version,
                       next_due_at=_next(trigger, clock.now()))
    db.add(rule)
    db.flush()
    return remember(db, uid, "utility.rule.create", body.request_id, original, view(rule))


def update(db, uid, rule_id, body):
    rule = db.scalar(select(UtilityRule).where(UtilityRule.id == rule_id, UtilityRule.user_id == uid).with_for_update())
    if rule is None:
        fail(404, "RULE_NOT_FOUND", "未找到本人的规则")
    if body.expected_version != rule.version:
        fail(409, "RULE_VERSION_CHANGED", "规则版本已变化，请刷新后修改", current_version=rule.version)
    if body.state is None and body.trigger is None:
        fail(422, "EMPTY_RULE_UPDATE", "请选择新的规则设置或状态")
    trigger = body.trigger.model_dump() if body.trigger else rule.trigger
    _validate_scopes(uid, rule.scope_refs, trigger)
    state = body.state or rule.state
    if state != rule.state or trigger != rule.trigger:
        resuming = state == "active" and rule.state == "paused"
        rule.state, rule.trigger = state, trigger
        rule.next_due_at = None if state == "paused" else (clock.now() if resuming else _next(trigger, clock.now()))
        rule.version += 1
    return rule


def _notice(db, uid, rule, key, fields):
    if db.get(UtilityNotice, (uid, key)) is not None:
        return None
    event = {"rule_id": rule.id, "event_key": key, "domain": "utility", "session_id": None,
             "cards": [notice_card(fields["text"])], **fields}
    db.add(UtilityNotice(user_id=uid, rule_id=rule.id, event_key=key, event=event))
    return event


def _scan(db, uid, rule, at):
    found = []
    low = set(rule.low_meters)
    for ref in rule.scope_refs:
        if rule.trigger["type"] == "monthly":
            for bill in provider.bills(db, uid, ref, at.strftime("%Y-%m")):
                if provider.payable(bill):
                    found.append(_notice(db, uid, rule, f"utility.bill:{bill.bill_ref}",
                                 {"type": "utility.bill", **provider.bill_view(bill), "text": f"{bill.period} 账单待核对"}))
        else:
            account = provider.binding(uid, ref)
            reading = provider.meter(db, uid, account["meter_ref"])
            if reading.balance_fen >= rule.trigger["threshold_fen"]:
                low.discard(reading.meter_ref)
            elif reading.status == "active" and reading.meter_ref not in low:
                low.add(reading.meter_ref)
                key = f"utility.low_balance:{reading.meter_ref}:{reading.version}"
                found.append(_notice(db, uid, rule, key, {"type": "utility.low_balance",
                             **provider.meter_view(reading), "text": "家庭预付表余额低于提醒阈值"}))
    rule.low_meters = sorted(low)
    return [event for event in found if event is not None]


def tick(db, uid):
    lock_user(db, uid)
    try:
        version = require_module(db, uid, "utility")
    except HTTPException as error:
        if error.status_code == 409 and error.detail.get("code") == "MODULE_DISCONNECTED":
            return []
        raise
    provider.collect_due(db, uid)
    rows = db.scalars(select(UtilityRule).where(UtilityRule.user_id == uid, UtilityRule.state == "active")
                      .order_by(UtilityRule.id).with_for_update()).all()
    now, events = clock.now(), []
    for rule in rows:
        if rule.module_version != version:
            # 恢复关联时只查当前期/当前读数，不补发断开期间的历史提醒。
            rule.module_version, rule.next_due_at = version, now
        due = rule.next_due_at
        while due is not None and due <= now:
            events.extend(_scan(db, uid, rule, due))
            # 表计是当前实测值，无历史采样时不能倒推逐日读数。
            anchor = now if rule.trigger["type"] == "low_balance" else due
            due = _next(rule.trigger, anchor + timedelta(seconds=1))
            rule.next_due_at = due
    db.flush()
    return events
