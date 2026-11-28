"""MCP 关联、资料授权、资金来源、提议和原单查询。"""
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..db import get_db
from ..models import User
from ..routes import current_user_id, require_entry
from . import banking, calendar
from .common import (MODULES, Disclosure, SceneOrder, connection, fail, get_order, iso, lock_user, with_ttl,
                     previous_request, ref, remember, require_module)

router = APIRouter(dependencies=[Depends(require_entry)])
DB = Annotated[Session, Depends(get_db)]
UID = Annotated[int, Depends(current_user_id)]
TextRef = Annotated[str, Field(min_length=1, max_length=128)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Switch(Body):
    connected: bool
    expected_version: int = Field(ge=1)


def connections_view(db, uid):
    items = []
    for module, (group, label, scenes) in MODULES.items():
        c = connection(db, uid, module)
        items.append({"module": module, "group": group, "label": label, "scenes": scenes, "connected": c.connected,
                      "version": c.version, "catalog_url": f"/api/mcp/catalog?service={module}"})
    return {"items": items, "groups": list(dict.fromkeys(i["group"] for i in items)),
            "connected_count": sum(i["connected"] for i in items), "total": len(items)}


@router.get("/api/mcp/connections")
def connections(db: DB, uid: UID):
    result = connections_view(db, uid)
    db.commit()
    return result


@router.put("/api/mcp/connections/{module}")
def set_connection(module: str, body: Switch, db: DB, uid: UID):
    lock_user(db, uid)
    item = connection(db, uid, module)
    if item.connected != body.connected:
        if item.version != body.expected_version:
            fail(409, "VERSION_CONFLICT", "服务状态已变化，请刷新", current_version=item.version)
        item.connected = body.connected
        item.version += 1
        if item.connected and module in {"utility", "travel"}:
            banking.provider(module).tick(db, uid)
    result = connections_view(db, uid)
    result["item"] = next(i for i in result["items"] if i["module"] == module)
    db.commit()
    return result


@router.get("/api/scene/funding-sources")
def sources(operation: str, ref: str, uid: UID, db: DB):
    return banking.funding(db, uid, operation, ref)


class ProposalContext(Body):
    session_id: TextRef
    request_id: TextRef
    source_ref: TextRef | None = None
    grant_ref: TextRef | None = None
    trip_id: TextRef | None = None
    pot_id: TextRef | None = None


class ProposalItem(Body):
    ref: TextRef
    ref_version: int = Field(ge=1)


class Proposal(ProposalContext, ProposalItem):
    operation: TextRef


class UtilityBillProposal(ProposalContext):
    operation: Literal["utility.pay"]
    items: list[ProposalItem] = Field(min_length=1, max_length=10)


@router.post("/api/scene/proposals")
def propose(body: Proposal | UtilityBillProposal, db: DB, uid: UID):
    data = body.model_dump(exclude_none=True)
    if isinstance(body, UtilityBillProposal):
        items = sorted(data.pop("items"), key=lambda item: item["ref"])
        if len({item["ref"] for item in items}) != len(items):
            fail(422, "INVALID_INPUT", "同一张账单只能勾选一次")
        if len(items) == 1:
            data.update(items[0])
        else:
            data["items"] = items
    if body.source_ref == "pot" or body.pot_id:
        if body.source_ref not in ("pot", "pot:" + (body.pot_id or "")) or not body.pot_id:
            fail(422, "INVALID_SOURCE", "请选择本人的具体心愿罐")
        data["source_ref"] = "pot:" + body.pot_id
    result = banking.propose(db, uid, data)
    db.commit()
    return result


def profiles(db, uid, kind):
    user = db.get(User, uid)
    if not user or not user.name:
        return []
    # 这里只提供每个比赛账号随种子生成的脱敏档案引用，不向模拟商家分享银行资料。
    label = "已核验的演示收货地址" if kind == "address" else user.name[:1] + "* · 演示乘客"
    return [{"ref": f"{kind}-{uid}", "masked_label": label, "verified": True}]


@router.get("/api/scene/profile-refs")
def profile_refs(kind: Literal["address", "passenger"], db: DB, uid: UID):
    return {"items": profiles(db, uid, kind)}


class Permission(Body):
    recipient: Literal["food", "shop", "travel"]
    purpose: TextRef
    fields: list[TextRef] = Field(default_factory=list, max_length=8)
    subject_ref: TextRef | None = None
    context_ref: TextRef
    allow: bool
    request_id: TextRef


@router.post("/api/scene/disclosures")
def disclose(body: Permission, db: DB, uid: UID):
    lock_user(db, uid)
    payload = body.model_dump()
    previous = previous_request(db, uid, "disclose", body.request_id, payload)
    if previous:
        return with_ttl(previous)
    module_version = require_module(db, uid, body.recipient)
    kind, purpose, field = ("passenger", "ticketing", "identity") if body.recipient == "travel" else ("address", "delivery", "address")
    if body.allow and not body.subject_ref:
        fail(422, "INVALID_SCOPE", "同意分享时请选择本人的档案")
    if body.subject_ref and body.subject_ref not in {r["ref"] for r in profiles(db, uid, kind)}:
        fail(404, "SUBJECT_NOT_FOUND", "本人档案不存在")
    if body.purpose != purpose or ((body.allow or body.fields) and set(body.fields) != {field}):
        fail(422, "INVALID_SCOPE", "本场景只可申请办理所需字段")
    if body.recipient == "travel":
        from .travel import _trip
        _trip(db, uid, body.context_ref)
    scope = {k: payload[k] for k in ("recipient", "purpose", "subject_ref", "context_ref")}
    previous_grants = db.scalars(select(Disclosure).where(Disclosure.user_id == uid, Disclosure.revoked.is_(False)))
    for grant in previous_grants:
        if all(grant.data[k] == v for k, v in scope.items() if v is not None):
            grant.revoked = True
    result = {"status": "withheld", **scope}
    if body.allow:
        expires = clock.now() + timedelta(minutes=30)
        data = {**scope, "fields": body.fields, "module_version": module_version}
        record = Disclosure(id=ref("G"), user_id=uid, data=data, expires=expires)
        db.add(record)
        result = {"status": "allowed", "grant_ref": record.id, "expires_at": iso(expires), **data}
    remember(db, uid, "disclose", body.request_id, payload, result)
    db.commit()
    return with_ttl(result)


@router.get("/api/scene/orders")
def orders(db: DB, uid: UID, domain: Literal["food","shop","utility","travel"] | None = None,
           trip_id: str | None = None, cursor: str | None = None, limit: int = Query(20, ge=1, le=50)):
    q = select(SceneOrder).where(SceneOrder.user_id == uid)
    if domain:
        q = q.where(SceneOrder.data["domain"].as_string() == domain)
    if trip_id:
        q = q.where(SceneOrder.data["trip_id"].as_string() == trip_id)
    if cursor:
        last = get_order(db, uid, cursor)
        q = q.where((SceneOrder.created_at < last.created_at) | ((SceneOrder.created_at == last.created_at) & (SceneOrder.id < last.id)))
    rows = db.scalars(q.order_by(SceneOrder.created_at.desc(), SceneOrder.id.desc()).limit(limit + 1)).all()
    return {"items": [banking.public_order({**r.data, "stale": not connection(db, uid, r.data["domain"]).connected})
                      for r in rows[:limit]], "next_cursor": rows[limit-1].id if len(rows) > limit else None}


@router.get("/api/scene/orders/{order_id}")
def order_detail(order_id: str, db: DB, uid: UID):
    lock_user(db, uid)
    row = get_order(db, uid, order_id)
    # 父单和退款子单都可作为返回入口，重复读取只完成一次原路入账。
    if row.data.get("refund_reserved_fen", 0):
        pending = db.scalars(select(SceneOrder).where(SceneOrder.user_id == uid,
                             SceneOrder.data["bank_state"].as_string() == "refund_pending"))
        for child in pending:
            if any(part["order_id"] == row.id for part in child.data["refund_parts"]):
                banking.reconcile(db, uid, child)
    result = banking.public_order(banking.reconcile(db, uid, row))
    db.commit()
    return result


def _local_time(raw, end=False):
    try:
        if len(raw) == 10:
            return datetime.combine(date.fromisoformat(raw), time.max if end else time.min)
        stamp = datetime.fromisoformat(raw)
        return stamp.astimezone(clock.TZ).replace(tzinfo=None) if stamp.tzinfo else stamp
    except ValueError:
        fail(422, "INVALID_TIME", "请输入 ISO 日期或时间")


@router.get("/api/scene/calendar/events")
def calendar_events(db: DB, uid: UID, purpose: Literal["meal", "trip", "occasion"],
                    start: str = Query(alias="from"), end: str = Query(alias="to")):
    return {"items": calendar.events(db, uid, purpose, _local_time(start), _local_time(end, True))}


def tick(db, uid):
    from . import commerce

    lock_user(db, uid)
    notifications = []
    for module in ("utility", "travel"):
        if connection(db, uid, module).connected:
            notifications.extend(banking.provider(module).tick(db, uid))
    commerce.tick(db, uid)
    return notifications
