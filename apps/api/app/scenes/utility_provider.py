"""公共支付本地机构。账单、表计实际读数和机构原单与银行账本分别保存。"""

import json
from datetime import datetime, timedelta

from sqlalchemy import JSON, DateTime, ForeignKey, String, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .. import clock
from ..config import get_settings
from ..db import Base
from ..money import fmt_yuan
from .common import fail, issue_quote, load_quote, require_module


CUSTOM_MIN_FEN = 1000
INSTITUTIONS = {"water": "水务机构", "electric": "供电机构"}


class UtilityBill(Base):
    __tablename__ = "scene_utility_bills"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    bill_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    household_ref: Mapped[str] = mapped_column(String(64))
    period: Mapped[str] = mapped_column(String(7))
    due_at: Mapped[datetime]
    due_fen: Mapped[int]
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(24), default="unpaid")
    auto_debit_state: Mapped[str] = mapped_column(String(24), default="none")
    order_id: Mapped[str | None] = mapped_column(String(80))


class UtilityMeter(Base):
    __tablename__ = "scene_utility_meters"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    meter_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    household_ref: Mapped[str] = mapped_column(String(64))
    balance_fen: Mapped[int] = mapped_column(default=1600)
    read_at: Mapped[datetime] = mapped_column(DateTime, default=clock.now)
    denoms_fen: Mapped[list] = mapped_column(JSON, default=lambda: [3000, 5000])
    max_balance_fen: Mapped[int] = mapped_column(default=20000)
    daily_limit: Mapped[int] = mapped_column(default=3)
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(24), default="active")


class UtilitySubmission(Base):
    __tablename__ = "scene_utility_submissions"
    order_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    operation: Mapped[str] = mapped_column(String(24))
    target_ref: Mapped[str] = mapped_column(String(64))
    amount_fen: Mapped[int]
    submitted_at: Mapped[datetime] = mapped_column(default=clock.now)
    applied_at: Mapped[datetime | None]
    projected_balance_fen: Mapped[int | None]
    actual_balance_fen: Mapped[int | None]


def iso(at):
    return at.replace(tzinfo=clock.TZ).isoformat() if at is not None else None


def _ref(uid, ref):
    return ref if uid == get_settings().demo_user_id else f"{ref}-U{uid}"


def current_period():
    return clock.now().strftime("%Y-%m")


def accounts(uid):
    bindings = []
    for code, short, institution, kind in (("W", "水费", "water", "postpaid"), ("E", "电费", "electric", "postpaid"),
                                           ("P", "预付电表", "electric", "prepaid")):
        row = {"household_ref": _ref(uid, "HH-" + code), "institution_ref": institution,
               "masked_label": f"家庭{short} · 尾号{('06' if kind == 'prepaid' else '11')}", "billing_type": kind}
        if kind == "prepaid":
            row["meter_ref"] = _ref(uid, "M06")
        bindings.append(row)
    return bindings


def binding(uid, ref):
    for item in accounts(uid):
        if ref in (item["household_ref"], item.get("meter_ref")):
            return item
    fail(404, "UTILITY_BINDING_NOT_FOUND", "没有找到本人的已核户号或表号")


def bills(db, uid, household_ref, period):
    account = binding(uid, household_ref)
    if account["household_ref"] != household_ref:
        fail(404, "HOUSEHOLD_NOT_FOUND", "户号不存在")
    try:
        first = datetime.strptime(period, "%Y-%m")
        if first.strftime("%Y-%m") != period:
            raise ValueError
    except ValueError:
        fail(422, "INVALID_PERIOD", "账期须使用 YYYY-MM")
    if account["billing_type"] != "postpaid" or first > clock.now():
        return []
    water = account["institution_ref"] == "water"
    code = "W" if water else "E"
    ref = _ref(uid, code + ("11" if period == "2026-11" else period))
    bill = db.get(UtilityBill, (uid, ref))
    if bill is None:
        # 11 月样例 W11 / E11 为 42 / 85 元，其他账期按月变额。
        month_offset = (first.year - 2026) * 12 + first.month - 11
        bill = UtilityBill(user_id=uid, bill_ref=ref, household_ref=household_ref, period=period,
                           due_at=first.replace(day=25, hour=23, minute=59),
                           due_fen=(4200 if water else 8500) + (month_offset % 3) * (200 if water else 300))
        # 两张已出历史账单分别演示原机构代扣和已销账，均不可再付。
        if period == "2026-09":
            if water:
                bill.status = "settled"
            else:
                bill.auto_debit_state = "accepted"
        db.add(bill)
        db.flush()
    return [bill]


def bill_view(bill):
    return {"bill_ref": bill.bill_ref, "household_ref": bill.household_ref, "version": bill.version,
            "period": bill.period, "due_at": iso(bill.due_at), "due_fen": bill.due_fen,
            "status": bill.status, "auto_debit_state": bill.auto_debit_state, "order_id": bill.order_id}


def meter(db, uid, meter_ref):
    account = binding(uid, meter_ref)
    if account.get("meter_ref") != meter_ref:
        fail(404, "METER_NOT_FOUND", "表号与已核户号不匹配")
    reading = db.get(UtilityMeter, (uid, meter_ref), with_for_update=True)
    if reading is None:
        reading = UtilityMeter(user_id=uid, meter_ref=meter_ref, household_ref=account["household_ref"])
        db.add(reading)
        db.flush()
    if reading.household_ref != account["household_ref"]:
        fail(422, "METER_BINDING_MISMATCH", "机构表号与已核户号不匹配")
    return reading


def meter_view(reading, *, pending=None):
    result = {"meter_ref": reading.meter_ref, "household_ref": reading.household_ref, "balance_fen": reading.balance_fen,
            "read_at": iso(reading.read_at), "denoms_fen": reading.denoms_fen, "max_balance_fen": reading.max_balance_fen,
            "custom_min_fen": CUSTOM_MIN_FEN, "version": reading.version, "status": reading.status}
    if pending is not None and reading.status == "active":
        result["status"] = "topup_pending"
        result["pending_topup"] = {"amount_fen": pending.amount_fen, "accepted_at": iso(pending.submitted_at)}
    return result


def payable(bill):
    return bill.status == "unpaid" and bill.auto_debit_state in ("none", "failed", "cancelled")


def _topup_submissions(reading):
    return select(UtilitySubmission).where(UtilitySubmission.user_id == reading.user_id,
        UtilitySubmission.operation == "utility.topup", UtilitySubmission.target_ref == reading.meter_ref)


def pending_topup(db, reading):
    return db.scalar(_topup_submissions(reading).where(UtilitySubmission.applied_at.is_(None)))


def _check_topup(db, reading, version, denomination):
    if reading.version != version:
        fail(409, "METER_UPDATED", "表计读数已更新，请重新报价", current_version=reading.version)
    if reading.status != "active":
        fail(422, "TOPUP_UNAVAILABLE", "表计状态或所选面额不支持充值")
    if denomination not in reading.denoms_fen and (denomination < CUSTOM_MIN_FEN or denomination % 100):
        fail(422, "INVALID_DENOM", "自定义金额需为 10 元以上的整元金额")
    pending = pending_topup(db, reading)
    if pending is not None:
        fail(409, "TOPUP_PENDING", "本表已有待到账充值，请查询原单", ref=pending.order_id)
    if reading.balance_fen + denomination > reading.max_balance_fen:
        fail(422, "METER_BALANCE_LIMIT", "充值后超过机构储值上限")
    day = clock.now().replace(hour=0, minute=0, second=0)
    count = db.scalar(select(func.count()).select_from(_topup_submissions(reading).where(
        UtilitySubmission.submitted_at >= day, UtilitySubmission.submitted_at < day + timedelta(days=1)).subquery()))
    if count >= reading.daily_limit:
        fail(422, "METER_DAILY_LIMIT", "已达机构当日充值次数上限")


def topup_quote(db, uid, meter_ref, version, denomination):
    reading = meter(db, uid, meter_ref)
    _check_topup(db, reading, version, denomination)
    return issue_quote(db, uid, "utility", "utility.topup", {
        "provider_ref": binding(uid, meter_ref)["institution_ref"], "item_ref": meter_ref, "quantity": 1,
        "base_fen": denomination, "fees_fen": 0, "total_fen": denomination, "required_grants": [],
        "terms": ("固定面额充值" if denomination in reading.denoms_fen else "自定义金额充值")
                 + "，以机构确认到账后的表计读数为准", "meter_ref": meter_ref,
        "meter_version": version, "household_ref": reading.household_ref,
        "projected_balance_fen": reading.balance_fen + denomination})


def resolve(db, uid, operation, ref, version=None):
    module_version = require_module(db, uid, "utility")
    if operation == "utility.pay":
        bill = db.get(UtilityBill, (uid, ref), with_for_update=True)
        if bill is None:
            fail(404, "BILL_NOT_FOUND", "没有找到本人已查询的账单")
        account = binding(uid, bill.household_ref)
        if version is not None and bill.version != version:
            fail(409, "BILL_UPDATED", "账单已更正，请按最新应缴额重新确认", current_version=bill.version)
        if not payable(bill):
            fail(409, "BILL_NOT_PAYABLE", "账单已受理、已销账或正在代扣，请查看原状态", ref=bill.order_id or ref)
        detail = {**bill_view(bill), "title": f"{bill.period} {account['masked_label']}", "total_fen": bill.due_fen,
                  "provider_ref": account["institution_ref"], "business_key": f"utility.pay:{ref}",
                  "rows": [["账单号", ref], ["账期", bill.period], ["账单版本", str(bill.version)]]}
    elif operation == "utility.topup":
        quote = load_quote(db, uid, ref, version=version, operation=operation)
        reading = meter(db, uid, quote["meter_ref"])
        if quote["household_ref"] != reading.household_ref:
            fail(422, "METER_BINDING_MISMATCH", "表号与本次报价的户号不匹配")
        _check_topup(db, reading, quote["meter_version"], quote["total_fen"])
        detail = {**quote, "title": "家庭预付电表充值", "business_key": f"utility.topup:{ref}",
                  "intent_key": f"utility.topup:{reading.meter_ref}",
                  "rows": [["表号", reading.meter_ref], ["充值前余额", fmt_yuan(reading.balance_fen) + " 元"],
                           ["预计充值后余额", fmt_yuan(quote["projected_balance_fen"]) + " 元"]]}
    else:
        fail(422, "INVALID_OPERATION", "不支持的公共支付操作")
    return {**detail, "risk": "YELLOW", "direction": "out", "module_version": module_version}


def resolve_bills(db, uid, items):
    bills = []
    lines = []
    for item in items:
        bill = resolve(db, uid, "utility.pay", item["ref"], item["ref_version"])
        bills.append({**bill, "domain": "utility"})
        account = binding(uid, bill["household_ref"])
        institution = INSTITUTIONS[account["institution_ref"]]
        lines.append({"ref": bill["bill_ref"], "ref_version": bill["version"], "title": account["masked_label"],
                      "subtitle": f"{institution} · 账期 {bill['period']} · v{bill['version']}",
                      "amount_fen": bill["due_fen"]})
    refs = [line["ref"] for line in lines]
    return {"domain": "utility", "direction": "out", "risk": "YELLOW", "module_version": bills[0]["module_version"],
            "business_key": "utility.pay:batch:" + json.dumps(refs), "title": f"缴纳家庭水电费 · {len(bills)} 笔",
            "total_fen": sum(line["amount_fen"] for line in lines), "bills": bills, "items": lines}


def _receipt(submission):
    settled = submission.applied_at is not None
    return {"provider_order_ref": "UTIL-" + submission.order_id,
            "provider_state": ("settled" if submission.operation == "utility.pay" else "credited") if settled else "pending",
            **({"meter_ref": submission.target_ref, "projected_balance_fen": submission.projected_balance_fen}
               if submission.operation == "utility.topup" else {"bill_ref": submission.target_ref}),
            **({"actual_balance_fen": submission.actual_balance_fen, "read_at": iso(submission.applied_at)}
               if submission.actual_balance_fen is not None else {})}


def execute(db, uid, operation, details, order_id):
    existing = db.get(UtilitySubmission, order_id)
    target = details["bill_ref"] if operation == "utility.pay" else details["meter_ref"]
    if existing is not None:
        if (existing.user_id, existing.operation, existing.target_ref, existing.amount_fen) != (
                uid, operation, target, details["total_fen"]):
            fail(409, "PROVIDER_ORDER_CONFLICT", "机构原单与本次办理信息冲突")
        return _receipt(existing)
    if operation == "utility.pay":
        bill = db.get(UtilityBill, (uid, target), with_for_update=True)
        if bill is None or not payable(bill) or bill.version != details["version"] or bill.due_fen != details["total_fen"]:
            fail(409, "BILL_UPDATED", "受理前账单状态已变化，请重新查账")
        bill.order_id, bill.status = order_id, "processing"
    elif operation == "utility.topup":
        reading = meter(db, uid, target)
        _check_topup(db, reading, details["meter_version"], details["total_fen"])
    else:
        fail(422, "INVALID_OPERATION", "不支持的公共支付操作")
    submission = UtilitySubmission(order_id=order_id, user_id=uid, operation=operation, target_ref=target,
                                   amount_fen=details["total_fen"], projected_balance_fen=details.get("projected_balance_fen"))
    db.add(submission)
    db.flush()
    return _receipt(submission)


def _apply(db, uid, submission):
    if submission.applied_at is None and clock.now() >= submission.submitted_at + timedelta(minutes=1):
        if submission.operation == "utility.pay":
            bill = db.get(UtilityBill, (uid, submission.target_ref), with_for_update=True)
            if bill is None or bill.order_id != submission.order_id:
                return _receipt(submission)
            bill.status = "settled"
        else:
            reading = meter(db, uid, submission.target_ref)
            reading.balance_fen += submission.amount_fen
            reading.version += 1
            reading.read_at = clock.now()
            submission.actual_balance_fen = reading.balance_fen
        submission.applied_at = clock.now()
        db.flush()
    return _receipt(submission)


def reconcile(db, uid, order):
    """模拟机构在一分钟后回执；同一原单重复查询/重放仅读已保存的到账结果。"""
    submission = db.get(UtilitySubmission, order.id, with_for_update=True)
    if submission is None or submission.user_id != uid:
        return {}
    return _apply(db, uid, submission)


def collect_due(db, uid):
    pending = db.scalars(select(UtilitySubmission).where(UtilitySubmission.user_id == uid,
                         UtilitySubmission.applied_at.is_(None),
                         UtilitySubmission.submitted_at <= clock.now() - timedelta(minutes=1)).with_for_update()).all()
    for submission in pending:
        _apply(db, uid, submission)
