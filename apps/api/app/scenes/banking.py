"""办理提议、银行网关和机构回执。资金只通过既有的双分录账本处理。"""
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from .. import clock
from ..auth import actions
from ..cards import action_display
from ..core_mock import shops
from ..core_mock.ledger import LedgerError, post
from ..models import Account, Card, ChatSession, PendingAction, WishPot
from ..money import fmt_yuan
from ..payments import payable
from ..policy import Risk, load_rules
from ..tools import ToolContext, bank_tool
from ..tools.gateway import AuthorizationChanged
from . import utility_provider
from .common import (SceneOrder, connection, fail, get_order, iso, lock_user, previous_request,
                     ref, remember, require_module)

OPERATIONS = {
    "food": ("buy", "cancel"), "shop": ("buy", "return"), "utility": ("pay", "topup"),
    "trip": ("waitlist", "hold", "withdraw", "buy", "deposit", "balance", "refund", "change"),
}
CATEGORIES = {"food": "餐饮", "shop": "购物", "utility": "生活缴费", "travel": "交通出行"}
POT_PURPOSES = {"food": ("餐", "饭", "外卖"), "shop": ("网购", "购物", "采购", "鞋"),
                "utility": ("水", "电", "缴费"), "travel": ("出行", "出差", "旅行", "交通", "机票", "车票")}


def domain_for(op):
    prefix, _, name = op.partition(".")
    if name not in OPERATIONS.get(prefix, ()):
        fail(422, "UNKNOWN_OPERATION", "未知场景操作")
    return "travel" if prefix == "trip" else prefix


def provider(domain):
    from . import commerce, travel, utility
    return {"food": commerce, "shop": commerce, "utility": utility, "travel": travel}[domain]


def resolve(db, uid, op, item, version=None):
    domain = domain_for(op)
    revision = require_module(db, uid, domain)
    d = provider(domain).resolve(db, uid, op, item, version)
    return {**d, "domain": domain, "module_version": revision}


def _sources(db, uid, domain, details, exclude=None):
    debit = db.scalars(select(Account).where(Account.user_id == uid, Account.kind == "debit")).one()
    cards = list(db.scalars(select(Card).where(Card.user_id == uid, Card.kind == "debit",
                                               Card.account_id == debit.id)))
    debit_card = next((c for c in cards if payable(db, c, uid)), None)
    pending = db.scalars(select(PendingAction).where(PendingAction.user_id == uid,
        PendingAction.status.in_(actions.ACTIVE), PendingAction.expires_at > clock.now()))
    held = {}
    for action in pending:
        if action.id == exclude or not action.reserved_fen:
            continue
        a = action.args
        acct = a.get("source_account_id") or a.get("from_account_id") or debit.id
        if a.get("pot_id"):
            pot = db.get(WishPot, a["pot_id"])
            if pot and pot.user_id == uid:
                acct = pot.account_id
        held[acct] = held.get(acct, 0) + action.reserved_fen

    def entry(account, key, kind, label, reason):
        amount = max(0, account.balance_fen - held.get(account.id, 0))
        if not reason and details["direction"] == "out" and amount < details["total_fen"]:
            reason = "可用余额不足"
        return {"source_ref": key, "type": kind, "masked_label": label, "available_fen": amount,
                "eligible": not reason, "reason": reason or "", "account": account}
    rows = [entry(debit, "debit", "debit", f"本人借记卡 · {debit.card_tail}",
                  "" if debit_card else "借记卡不可支付")]
    for pot in db.scalars(select(WishPot).where(WishPot.user_id == uid)):
        account = db.get(Account, pot.account_id)
        if not account or account.user_id != uid:
            continue
        reason = ""
        if pot.status != "active" or account.status != "active" or (pot.until and pot.until < clock.now().date()):
            reason = "心愿罐已到期或已释放"
        elif not any(word in pot.purpose for word in ("生活", "日常", "心愿", *POT_PURPOSES[domain])):
            reason = "本单与心愿罐用途不符"
        rows.append(entry(account, "pot:" + pot.id, "pot", "心愿罐 · " + pot.purpose, reason))
    return rows


def funding(db, uid, op, item):
    d = resolve(db, uid, op, item)
    if d["direction"] != "out":
        return {"requires_source": False, "default_ref": None, "sources": []}
    return {"requires_source": True, "default_ref": "debit", "sources": [{k: v for k, v in row.items() if k != "account"}
            for row in _sources(db, uid, d["domain"], d)]}


def source(db, uid, d, key, exclude=None):
    for row in _sources(db, uid, d["domain"], d, exclude):
        if row["source_ref"] == key:
            if not row["eligible"]:
                fail(409, "SOURCE_UNAVAILABLE", row["reason"])
            return row
    fail(404, "SOURCE_NOT_FOUND", "资金来源不存在")


def refund_allocations(db, uid, d):
    parts = d.get("refund_parts") or [{"order_id": d.get("parent_order_id"), "amount_fen": d["total_fen"]}]
    if sum(p["amount_fen"] for p in parts) != d["total_fen"] or len({p["order_id"] for p in parts}) != len(parts):
        fail(409, "REFUND_CHANGED", "原单可退额已变化")
    result = []
    for p in parts:
        parent = get_order(db, uid, p["order_id"])
        paid = parent.data
        remaining = paid["amount_fen"] - paid.get("refund_fen", 0) - paid.get("refund_reserved_fen", 0)
        if (paid["details"]["direction"] != "out" or p["amount_fen"] <= 0 or p["amount_fen"] > remaining):
            fail(409, "REFUND_CHANGED", "超出原单可退余额")
        result.append((parent, p["amount_fen"]))
    return result


def _reject_submitted(db, uid, business_key, operation=None):
    query = select(SceneOrder.id).where(SceneOrder.user_id == uid, SceneOrder.business_key == business_key)
    if operation:
        query = query.where(SceneOrder.data["operation"].as_string() == operation)
    order_id = db.scalar(query)
    if order_id:
        fail(409, "ALREADY_SUBMITTED", "该笔业务已受理，请查看原单。", ref=order_id)


CHANGED_BILLS = "有账单在确认前发生变化，这次没有扣款，请重新勾选。"


def _resolve_selection(db, uid, selection):
    if "items" in selection:
        details = utility_provider.resolve_bills(db, uid, selection["items"])
        for bill in details["bills"]:
            _reject_submitted(db, uid, bill["business_key"])
        return details
    return resolve(db, uid, selection["operation"], selection["ref"], selection["ref_version"])


def _bill_card_item(item):
    return {key: item[key] for key in ("ref", "title", "subtitle", "amount_fen")}


def _bill_changed(exc):
    return exc.detail["code"] in {"BILL_NOT_FOUND", "BILL_UPDATED", "BILL_NOT_PAYABLE",
                                  "UTILITY_BINDING_NOT_FOUND", "ALREADY_SUBMITTED"}


def checked(db, uid, a, exclude=None):
    try:
        d = _resolve_selection(db, uid, a)
    except HTTPException as exc:
        if "items" in a and exclude and _bill_changed(exc):
            raise AuthorizationChanged(CHANGED_BILLS) from exc
        raise
    if "items" in a and a["items"] != d["items"]:
        raise AuthorizationChanged(CHANGED_BILLS)
    if (d["business_key"], d["total_fen"], d["direction"], d["module_version"]) != (
            a["business_key"], a["settlement_fen"], a["direction"], a["module_version"]):
        fail(409, "ACTION_STALE", "办理对象、金额或服务版本已变化")
    if "items" not in a:
        _reject_submitted(db, uid, d["business_key"])
    if d["direction"] == "out":
        source(db, uid, d, a["source_ref"], exclude)
    elif d["direction"] == "in":
        refund_allocations(db, uid, d)
    return d


def policy_context(db, a, env):
    ctx = actions.base_context(db, env, tool=a["tool"], amount_fen=a["amount_fen"])
    try:
        d = checked(db, env.user_id, a, env.exclude.id if env.exclude else None)
        ctx.base_level = Risk[d["risk"]]
        if a["operation"] == "shop.buy":
            merchant = shops.SHOPS.get(d["provider_ref"])
            limit = next(rule["yellow_max_fen"] for rule in load_rules()["rules"] if rule["id"] == "cumulative_outflow")
            # 即时普通小额实物按本单办理。可转赠储值、非合作商户及超出累计黄级额度均需重新定级。
            if d.get("instant") or not merchant or not merchant.whitelisted:
                ctx.base_level = Risk.RED
            ctx.facts["scene_shopping_over_limit"] = ctx.outflow_today_fen + d["total_fen"] > limit
        if d["direction"] == "out":
            pay = source(db, env.user_id, d, a["source_ref"], env.exclude.id if env.exclude else None)
            ctx.balance_fen = pay["available_fen"]
    except HTTPException as exc:
        ctx.block_reason = exc.detail["message"]
    return ctx


def _display_rows(rows):
    return [[key, datetime.fromisoformat(value).strftime("%m-%d %H:%M")
             if key in {"最晚送达", "出发时间", "截止时间"} and value else value] for key, value in rows]


def propose(db, uid, body):
    lock_user(db, uid)
    op = body["operation"]
    existing = previous_request(db, uid, op, body["request_id"], body)
    if existing:
        return existing
    session = db.get(ChatSession, body["session_id"])
    if not session or session.user_id != uid:
        fail(404, "SESSION_NOT_FOUND", "会话不存在")
    if session.channel != "app":
        fail(409, "BANK_APP_REQUIRED", "请回到银行 App 办理")
    actions.expire_stale(db, uid)
    if op in {"food.buy", "shop.buy"}:
        # 成交会改变库存版本。同一报价重提先返回原单，再考虑核价。
        _reject_submitted(db, uid, body["ref"], op)
    d = _resolve_selection(db, uid, body)
    target = {"items": d["items"]} if "items" in body else {"ref": body["ref"], "ref_version": body["ref_version"]}
    for field in ("trip_id", "grant_ref"):
        if body.get(field) and d.get(field) != body[field]:
            fail(409, "SCOPE_CHANGED", "提议与本次行程或资料许可不匹配")
    direction = d["direction"]
    # 同一会话里的同一项选择发生变化时，旧批准不能继续办理；独立账单和行程意向保留。
    intent = d.get("intent_key") or d.get("parent_order_id") or d.get("trip_id") or (
        session.id if op in ("food.buy", "shop.buy") else d["business_key"])
    key = body.get("source_ref") or "debit"
    if direction != "out":
        if body.get("source_ref"):
            fail(422, "SOURCE_FIXED", "此操作无需选择付款来源")
        key = get_order(db, uid, d["parent_order_id"]).data["source_ref"] if direction == "in" else None
    active = db.scalars(select(PendingAction).where(PendingAction.user_id == uid,
        PendingAction.tool.in_(("scene.pay", "scene.service", "scene.refund")), PendingAction.status.in_(actions.ACTIVE)))
    void_ids = []
    void_reason = "已更换办理选择或资金来源，这张确认卡已作废，没有发生资金变动。"
    for old in active:
        old_op = old.args["operation"]
        ticket_choice = op in {"trip.buy", "trip.balance"} and old_op in {"trip.buy", "trip.balance"}
        if old_op != op and not ticket_choice:
            continue
        same_item = old_op == op and old.args["business_key"] == d["business_key"]
        same_choice = old.args.get("intent_key") == intent and (ticket_choice or old.session_id == session.id)
        if not same_item and not same_choice:
            continue
        if same_item and old.args["source_ref"] == key and all(old.args.get(k) == v for k, v in target.items()):
            from ..cards import confirm_card
            result = {"action_id": old.id, "digest": old.digest, "card": confirm_card(old), "trace_id": old.trace_id}
            return remember(db, uid, op, body["request_id"], body, result)
        actions._invalidate(db, old, void_reason)
        void_ids.append(old.id)
    pay = source(db, uid, d, key) if direction == "out" else None
    tool = {"out": "scene.pay", "in": "scene.refund", "none": "scene.service"}[direction]
    args = {"operation": op, "tool": tool, "business_key": d["business_key"], "intent_key": intent,
            **target, "module_version": d["module_version"],
            "amount_fen": d["total_fen"] if pay else 0, "settlement_fen": d["total_fen"],
            "direction": direction, "source_ref": key, "source_account_id": pay["account"].id if pay else None}
    checked(db, uid, args)
    trace = uuid4().hex[:16]
    rows = [*_display_rows(d.get("rows", [])), ["业务", d["title"]], ["本单金额", fmt_yuan(d["total_fen"]) + " 元"]]
    if pay:
        rows.append(["资金来源", pay["masked_label"]])
    if direction == "in":
        rows.append(["退款去向", "原支付账户"])
    verb = {"out": "付款", "in": "退款申请提交", "none": "业务办理"}[direction]
    fields = {"operation": op, "source_ref": key}
    if "ref" in body:
        fields["ref"] = body["ref"]
    display = action_display(title=d["title"], verb=verb, summary=d["title"] + " " + fmt_yuan(d["total_fen"]) + "元",
                             rows=rows, amount_fen=d["total_fen"], fields=fields)
    if "items" in target:
        display["items"] = [_bill_card_item(item) for item in target["items"]]
    result = actions.propose_action(ToolContext(db, uid, session, trace, []), tool=tool, args=args, display=display)
    card = result.card or {}
    action_id = card.get("action_id") or result.data.get("action_id")
    if not action_id:
        fail(409, "ACTION_BLOCKED", result.data.get("reason") or card.get("text") or "当前无法办理")
    action = db.get(PendingAction, action_id)
    if void_ids:
        card.update(void_action_ids=void_ids, void_reason=void_reason)
        action.display = {**action.display, "void_action_ids": void_ids, "void_reason": void_reason}
    return remember(db, uid, op, body["request_id"], body,
                    {"action_id": action.id, "digest": action.digest, "card": card, "trace_id": trace})


def _post(db, account, direction, amount, d, key):
    return post(db, account=account, direction=direction, amount_fen=amount, counterparty=d["title"][:64],
                category=CATEGORIES[d["domain"]], contra_code="CLEARING:SCENE", channel="agent", idempotency_key=key)


def _execute_order(db, user_id, args, d, pay, idempotency_key):
    order_id = ref("O")
    parts = []
    txn = None
    if d["direction"] == "out":
        txn = _post(db, pay["account"], "out", d["total_fen"], d, idempotency_key)
    elif d["direction"] == "in":
        for parent, amount in refund_allocations(db, user_id, d):
            parts.append({"order_id": parent.id, "amount_fen": amount, "source_ref": parent.data["source_ref"]})
            parent.data = {**parent.data, "refund_reserved_fen": parent.data.get("refund_reserved_fen", 0) + amount}
    data = {"order_id": order_id, "domain": d["domain"], "operation": args["operation"], "summary": d["title"],
            "details": d, "trip_id": d.get("trip_id"), "parent_order_id": d.get("parent_order_id"),
            "source_ref": args["source_ref"], "account_ref": args["source_account_id"], "amount_fen": d["total_fen"],
            "bank_state": {"in": "refund_pending", "out": "paid", "none": "unpaid"}[d["direction"]],
            "refund_parts": parts, "refund_fen": 0, "receipt_ref": txn.txn_no if txn else None,
            "provider_state": "pending", "created_at": iso(), "as_of": iso(), "stale": False}
    if d["direction"] == "out":
        data["source_label"] = pay["masked_label"]
    if parts:
        data["refund_sources"] = [{**p, "status": "pending", "receipt_ref": None} for p in parts]
        source_keys = {p["source_ref"] for p in parts}
        data["source_ref"] = next(iter(source_keys)) if len(source_keys) == 1 else "multiple"
    order = SceneOrder(id=order_id, user_id=user_id, business_key=d["business_key"], data=data)
    db.add(order)
    db.flush()
    updates = provider(d["domain"]).execute(db, user_id, args["operation"], d, order_id)
    updates = dict(updates)
    receipt_rows = updates.pop("receipt_rows", [])
    order.data = {**order.data, **updates}
    db.flush()
    provider_label = {"pending": "处理中", "accepted": "已接单" if d["domain"] == "food" else "已受理",
                      "settled": "已销账", "credited": "已到账", "cancelled": "已取消", "return_accepted": "退货中",
                      "withdrawn": "已撤回", "held": "已预留", "presale": "已预订", "waiting": "候补中",
                      "issued": "已出票", "issuing": "出票中", "refund_accepted": "退票已受理",
                      "changed": "已改签"}.get(order.data["provider_state"], "状态待确认")
    bank_label = {"paid": "已扣款", "refund_pending": "退款处理中", "unpaid": "未扣款"}[data["bank_state"]]
    return order, {
        "status": "succeeded", "order_id": order_id, "txn_no": data["receipt_ref"],
        "receipt_rows": [["订单号", order_id], ["银行状态", bank_label], ["机构状态", provider_label],
                         *_display_rows(receipt_rows)],
    }


@bank_tool(name="scene.pay", domain="automation", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
           moves_money=True, needs_payment_agreement=True, policy_context=policy_context)
@bank_tool(name="scene.refund", domain="automation", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
           policy_context=policy_context)
@bank_tool(name="scene.service", domain="automation", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
           policy_context=policy_context)
def execute(db, args, *, idempotency_key, user_id):
    lock_user(db, user_id)
    try:
        d = checked(db, user_id, args, idempotency_key)
        pay = source(db, user_id, d, args["source_ref"], idempotency_key) if d["direction"] == "out" else None
        if "items" in args:
            items = []
            for index, (line, bill) in enumerate(zip(d["items"], d["bills"], strict=True)):
                order, _ = _execute_order(db, user_id, args, bill, pay, f"{idempotency_key}-{index}")
                items.append({**_bill_card_item(line), "order_id": order.id, "provider_state": order.data["provider_state"]})
            return {"status": "succeeded", "items": items}
        _, result = _execute_order(db, user_id, args, d, pay, idempotency_key)
        return result
    except HTTPException as exc:
        if "items" in args and _bill_changed(exc):
            raise AuthorizationChanged(CHANGED_BILLS) from exc
        raise LedgerError(exc.detail["message"]) from exc


def reconcile(db, uid, row):
    d = row.data
    if not connection(db, uid, d["domain"]).connected:
        return {**d, "stale": True}
    adapter = provider(d["domain"])
    updates = adapter.reconcile(db, uid, row) if hasattr(adapter, "reconcile") else {}
    updates = dict(updates or {})
    ready = updates.pop("refund_ready", False)
    if ready and row.data["bank_state"] == "refund_pending":
        receipts = []
        for i, part in enumerate(row.data["refund_parts"]):
            parent = get_order(db, uid, part["order_id"])
            amount = part["amount_fen"]
            account = db.get(Account, parent.data["account_ref"])
            if not account or account.user_id != uid:
                fail(409, "REFUND_ACCOUNT_CHANGED", "退款需按原账户对账")
            txn = _post(db, account, "in", amount, row.data["details"], row.id + "-r" + str(i))
            receipts.append(txn.txn_no)
            refunded = parent.data.get("refund_fen", 0) + amount
            parent.data = {**parent.data, "refund_fen": refunded,
                           "refund_reserved_fen": parent.data["refund_reserved_fen"] - amount,
                           "bank_state": "refunded" if refunded == parent.data["amount_fen"] else "paid"}
        credited = [{**part, "status": "credited", "receipt_ref": receipt}
                    for part, receipt in zip(d["refund_parts"], receipts)]
        updates.update(bank_state="refunded", receipt_ref=receipts[0], refund_fen=d["amount_fen"],
                       refund_sources=credited)
    row.data = {**row.data, **updates, "as_of": iso(), "stale": False}
    return row.data


def public_order(d):
    return {k:v for k,v in d.items() if k not in {"details", "account_ref", "refund_parts", "refund_reserved_fen", "provider_event_ids", "provider_event_version"}}
