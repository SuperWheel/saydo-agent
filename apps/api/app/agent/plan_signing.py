"""Scope and bank authentication for ordinary dated shopping plans."""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import object_session
from sqlalchemy.orm.attributes import flag_modified

from ..auth import actions
from ..auth.tokens import compute_digest
from ..cards import action_display, confirm_card
from ..clock import now
from ..core_mock.ledger import LedgerError
from ..core_mock import shops
from ..models import Account, AuthChallenge, PendingAction, TaskPlan
from ..money import fmt_yuan
from ..policy import Risk
from ..security import ownership
from ..tools import bank_tool
from ..tools import automation as auto


def _orders(plan):
    return [s for s in plan.steps if s.get("purchase", {}).get("auto_pay")
            and s["status"] not in ("done", "cancelled", "removed", "expired")]


def scope(db, plan, step):
    from .planner import _REF, _resolve
    from ..tools.gateway import GatewayError

    p = step["purchase"]
    quote_step = next(s for s in plan.steps if s["id"] == _REF.fullmatch(step["args"]["quote_id"])[1])
    try:
        pot_id = _resolve(plan, {"id": step["args"].get("pot_id")})["id"]
    except GatewayError:
        return None  # A separate deposit must finish before the funding account exists.
    pot = auto._own_pot(db, plan.user_id, pot_id) if pot_id else None
    if pot_id and not pot:
        return None
    item = next((i for i in shops.CATALOG if i.sku == p["sku"]), None)
    recipient = quote_step["args"].get("for_whom", "")
    if not item or recipient != p["for_whom"]:
        return None
    account = db.get(Account, pot.account_id) if pot else auto._debit(db, plan.user_id)
    return {"step_id": step["id"], "plan_id": plan.id, "plan_version": plan.version,
            "user_id": plan.user_id, "recipient": recipient, "shop_id": item.shop_id, "sku": p["sku"],
            "pot_id": pot_id, "account_id": account.id, "event_date": str(plan.event_date),
            "run_at": plan.due_at.isoformat() if plan.due_at else p["run_at"],
            "delivery_date": p["delivery_date"], "budget_fen": p["budget_fen"]}


def _verified(db, action):
    proof = action.display.get("authorization") or {}
    if (action.tool != "plan.sign" or action.level != "YELLOW" or proof.get("version") != 2
            or proof.get("source") != "bank_app" or proof.get("result") != "passed"
            or proof.get("action_id") != action.id or proof.get("digest") != action.digest
            or proof.get("user_id") != action.user_id or len(proof.get("factors", [])) != 1
            or action.digest != compute_digest(action.tool, action.args, action.user_id, action.nonce)):
        return False
    challenge = db.scalars(select(AuthChallenge).where(
        AuthChallenge.action_id == action.id, AuthChallenge.status == "passed")).first()
    return bool(challenge and challenge.factors_passed == proof["factors"])


def _signature_action(db, plan, action_id):
    action = ownership.owned(db, PendingAction, action_id, plan.user_id) if db and action_id else None
    if (action and action.tool == "plan.sign" and action.session_id == plan.session_id
            and action.args.get("plan_id") == plan.id):
        return action
    return None


def signed(db, plan, step):
    a = _signature_action(db, plan, step.get("signature_id"))
    return bool(a and a.status == "succeeded" and _verified(db, a)
                and scope(db, plan, step) in a.args["orders"])


def ensure(ctx, plan):
    """Return the sign card for the currently resolvable unsigned nodes, if any."""
    db = ctx.db
    orders = [s for s in _orders(plan) if not signed(db, plan, s)]
    scopes = [scope(db, plan, s) for s in orders]
    if not orders or None in scopes:
        return None
    actions.expire_stale(db, plan.user_id)
    args = {"plan_id": plan.id, "orders": scopes}
    old = _signature_action(db, plan, orders[0].get("signature_id"))
    if old and old.status in actions.ACTIVE:
        if old.args == args:
            return confirm_card(old)
        actions.cancel(db, action_id=old.id, user_id=plan.user_id)
    rows = []
    for item in scopes:
        product = next(i for i in shops.CATALOG if i.sku == item["sku"])
        account = db.get(Account, item["account_id"])
        pot = auto._own_pot(db, plan.user_id, item["pot_id"]) if item["pot_id"] else None
        source = f"心愿罐「{pot.purpose}」" if pot else f"{account.name} · 尾号 {account.card_tail}"
        rows.extend([["商品 / 商户", product.name + " · " + shops.SHOPS[item["shop_id"]].label],
                     ["收礼人", item["recipient"] or "自己"], ["付款来源", source],
                     ["执行 / 送达", item["run_at"][:16].replace("T", " ") + " / " + item["delivery_date"]],
                     ["单项上限", "¥" + fmt_yuan(item["budget_fen"])]])
    rows.append(["总授权上限", "¥" + fmt_yuan(sum(item["budget_fen"] for item in scopes))])
    display = action_display(title="签署购物计划", verb="授权计划", rows=rows,
                             summary=f"授权「{plan.goal}」范围内的到期黄色订单各支付一次")
    result = actions.propose_action(ctx, tool="plan.sign", args=args, display=display)
    if result.card and result.card.get("type") == "confirm":
        for s in orders:
            s["signature_id"] = result.card["action_id"]
        flag_modified(plan, "steps")
    return result.card


def pending_card(plan):
    db = object_session(plan)
    for s in _orders(plan):
        a = _signature_action(db, plan, s.get("signature_id"))
        if a and a.status == "pending" and now() < a.expires_at:
            return confirm_card(a)
    return None


def pay(db, plan, step, action):
    """Use this node's bank signature only for its current, matching yellow payment."""
    terms = scope(db, plan, step)
    args = action.args
    pot = auto._own_pot(db, action.user_id, args["pot_id"]) if args.get("pot_id") else None
    account_id = pot.account_id if pot else args["from_account_id"]
    valid = (terms and signed(db, plan, step) and plan.status in ("running", "waiting")
             and step["status"] == "pending" and not step.get("requires_new_order")
             and action.status == "pending" and action.tool == "order.pay" and action.level == "YELLOW"
             and action.user_id == plan.user_id and action.session_id == plan.session_id
             and args["plan_order_key"] == f"plan:{plan.id}:{step['id']}"
             and args["shop_id"] == terms["shop_id"] and args["sku"] == terms["sku"]
             and args["pot_id"] == terms["pot_id"] and account_id == terms["account_id"]
             and 0 < args["amount_fen"] <= terms["budget_fen"] and args["delivery_date"] == terms["delivery_date"]
             and datetime.fromisoformat(terms["run_at"]) <= now()
             and now().date() <= date.fromisoformat(terms["delivery_date"]))
    if not valid:
        out = actions._invalidate(db, action, "订单超出已签计划的付款范围")
        return out.status, out.card
    if bad := actions._revalidate(db, action):
        return bad.status, bad.card
    signature = db.get(PendingAction, step["signature_id"])
    action.display = {**action.display, "rows": [*action.display["rows"], ["本次办理", "复用计划签约，新增确认 0 次、验证 0 次"]],
                      "authorization": {
        **signature.display["authorization"], "source": "plan", "signing_action_id": signature.id,
        "plan_id": plan.id, "step_id": step["id"]}}
    out = actions._execute(db, action)
    return out.status, {**out.card, "action_id": action.id}


@bank_tool(name="plan.sign", domain="automation", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
           description="在银行确认并验证后，签署一份有明确范围的购物计划。")
def sign(db, args, *, idempotency_key, user_id):
    plan = ownership.owned(db, TaskPlan, args["plan_id"], user_id)
    action = _signature_action(db, plan, idempotency_key) if plan else None
    if (not plan or plan.status not in ("draft", "running", "waiting")
            or action is None or not _verified(db, action)):
        raise LedgerError("计划已结束或未完成本次签约核身")
    nodes = [s for s in _orders(plan) if s.get("signature_id") == action.id]
    if (not nodes or [scope(db, plan, s) for s in nodes] != args["orders"]
            or any(now().date() > date.fromisoformat(item["delivery_date"]) for item in args["orders"])):
        raise LedgerError("计划范围已变更或过期，请重新签署")
    for s in nodes:
        s["signature_sync_pending"] = True
        if s["status"] == "awaiting_signature":
            s["status"], s["note"] = "pending", ""
    if plan.status == "draft":
        plan.status = "running"
    flag_modified(plan, "steps")
    return {"status": "succeeded", "plan_id": plan.id, "receipt_rows": [["授权范围", action.display["summary"]]]}
