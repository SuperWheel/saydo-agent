"""订阅读取授权。会话只保存当前授权范围，明细随查询生成。"""

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..auth.actions import ACTIVE, PolicyEnv, propose_action
from ..cards import action_display, notice_card
from ..clock import now
from ..core_mock.ledger import LedgerError
from ..flags import kill_switch_on
from ..models import Account, AuthChallenge, ChatSession, PendingAction
from ..policy import PolicyContext, Risk
from . import ToolContext, ToolResult, bank_tool

PURPOSE = "subscription.read"
VERSION = 1
MINUTES = 15
GRANT_KEY = "subscription_read"


def account_for(ctx: ToolContext) -> Account | None:
    query = select(Account).where(Account.user_id == ctx.user_id, Account.kind.in_(("debit", "credit")))
    text = ctx.user_texts[0] if ctx.user_texts else ""
    if tail := re.search(r"尾号\s*(\d{4})", text):
        return ctx.db.scalar(query.where(Account.card_tail == tail[1]))
    if "信用卡" in text:
        return ctx.db.scalar(query.where(Account.kind == "credit").order_by(Account.id))
    if "借记卡" not in text and (grant := (ctx.session.state or {}).get(GRANT_KEY)):
        return ctx.db.scalar(query.where(Account.id == grant.get("account_id")))
    return ctx.db.scalar(query.where(Account.kind == "debit").order_by(Account.id))


def account_label(account: Account) -> str:
    return f"{account.name}（尾号 {account.card_tail}）"


def covers(session: ChatSession, user_id: int, account_id: int, scope: str, days: int) -> bool:
    grant = (session.state or {}).get(GRANT_KEY) or {}
    if (session.channel != "app" or session.user_id != user_id or grant.get("user_id") != user_id
            or grant.get("session_id") != session.id or grant.get("account_id") != account_id
            or grant.get("purpose") != PURPOSE or grant.get("version") != VERSION):
        return False
    return (now() < datetime.fromisoformat(grant["expires_at"])
            and (grant["scope"] == "overview" or grant["scope"] == scope and days <= grant["days"]))


def check_read(ctx: ToolContext, account: Account | None, *, op: str, days: int = 0,
               merchant: str | None = None) -> ToolResult | None:
    if ctx.channel != "app" or ctx.session.channel != "app":
        msg = "请回到银行网页，在本人会话中确认订阅读取范围并完成核身。"
        return ToolResult({"status": "blocked", "reason": msg}, notice_card(msg, "warning") | {"requires_app": True})
    if account is None or ctx.session.user_id != ctx.user_id:
        msg = "只能查看本人名下的账户，请核对账户。"
        return ToolResult({"status": "blocked", "reason": msg}, notice_card(msg, "warning"))
    # 同一会话改了账户或范围，之前还在等确认/核身的读取卡就不能再签发那份授权。
    pending = select(PendingAction).where(PendingAction.session_id == ctx.session.id,
                                          PendingAction.user_id == ctx.user_id,
                                          PendingAction.tool == "sub.authorize_read",
                                          PendingAction.status.in_(ACTIVE)).with_for_update()
    binding = (account.id, op, days, merchant)
    for action in ctx.db.scalars(pending):
        if tuple(action.args.get(k) for k in ("account_id", "scope", "days", "merchant")) != binding:
            action.status = "invalidated"
            audit.record(ctx.db, action.trace_id, "action_invalidated",
                         {"action_id": action.id, "reason": "订阅读取请求已变更"}, ctx.session.id)
    if covers(ctx.session, ctx.user_id, account.id, op, days):
        return None
    label = {"upcoming": f"未来 {days} 天的订阅扣费、金额和余额是否够扣",
             "cancel": "供选择拟停代扣的商户、扣费金额及周期、协议状态和商户侧指引",
             "overview": "近 400 天识别的订阅、商户、代扣状态、金额、预计扣费及余额是否够扣"}[op]
    display = action_display(title="订阅读取授权", verb="授权读取订阅", summary="授权查看本人的订阅扣费",
                             rows=[["账户", account_label(account)], ["读取范围", label],
                                   ["用途", "仅供本会话查看订阅，本次不会扣款或停止代扣"],
                                   ["有效期", f"核身成功后 {MINUTES} 分钟，仅限本会话"]],
                             fields={"op": "authorize_subscription_read", "scope": op, "days": days})
    args = {"purpose": PURPOSE, "version": VERSION, "account_id": account.id, "session_id": ctx.session.id,
            "scope": op, "days": days, "merchant": merchant}
    return propose_action(ctx, tool="sub.authorize_read", args=args, display=display,
                          data={"reply": "请核对账户、读取范围和有效期，确认并完成核身后即可查看。"})


def _read_context(db: Session, args: dict, env: PolicyEnv) -> PolicyContext:
    session = db.get(ChatSession, args["session_id"])
    account = db.get(Account, args["account_id"])
    valid = (session and session.user_id == env.user_id and session.channel == "app" and env.channel == "app"
             and (not env.exclude or env.exclude.session_id == session.id)
             and account and account.user_id == env.user_id and account.kind in ("debit", "credit")
             and args["purpose"] == PURPOSE and args["version"] == VERSION)
    return PolicyContext(tool="sub.authorize_read", base_level=Risk.YELLOW, injection_flag=env.injection_flag,
                         channel=env.channel, kill_switch=kill_switch_on(db),
                         block_reason=None if valid else "订阅读取范围或所属账户已变更")


def require_verified(db: Session, action_id: str) -> None:
    challenge = db.scalar(select(AuthChallenge).where(AuthChallenge.action_id == action_id,
                                                       AuthChallenge.status == "passed"))
    if challenge is None or not challenge.factors_passed:
        raise LedgerError("必须先完成本次动作的本人核身")


@bank_tool(name="sub.authorize_read", domain="subscription", base_risk=Risk.YELLOW,
           side_effect=True, llm_visible=False, policy_context=_read_context,
           stop_loss_if=lambda args: args.get("scope") == "cancel",
           description="在核身成功后为当前会话授权读取指定账户的订阅范围。")
def authorize(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    require_verified(db, idempotency_key)
    session = db.get(ChatSession, args["session_id"])
    expires = now() + timedelta(minutes=MINUTES)
    grant = {k: args[k] for k in ("session_id", "account_id", "scope", "days", "purpose", "version")}
    grant.update(user_id=user_id, action_id=idempotency_key, expires_at=expires.isoformat())
    session.state = {**(session.state or {}), GRANT_KEY: grant}
    return {"status": "succeeded", "expires_at": expires.isoformat(),
            "receipt_rows": [["授权到期", f"{expires:%Y-%m-%d %H:%M:%S}"], ["结果", "已授权读取，未发生扣款"]]}
