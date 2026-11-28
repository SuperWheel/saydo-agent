"""当前会话里，独立转账确认卡的口头取消与改金额。"""

import re
import unicodedata

from sqlalchemy import select

from ..cards import notice_card
from ..models import AuditLog, PendingAction
from ..money import fmt_yuan, parse_amount
from ..nlu import resolve_payee
from ..tools import ToolContext, ToolResult
from ..tools.transfer import action_created_seq, modify_amount, pending_transfers, void_transfer

_OTHER = re.compile(r"订阅|计划|定时|订单|锁定")
_CANCEL = re.compile(r"(?:算了(?:不转了?)?|不转了|不要转了|取消|先不办了|不用了)")
_PAYEE = re.compile(r"(?:给)?(.+?)(?:的)?(?:那笔|这笔)")
_MODIFY = re.compile(r"(?:(?:不对|金额错了|应该是|改成)[，,、：:\s]*)+")
_ASK_AMOUNT = {"改一下", "改金额", "金额改一下"}
_QUESTION = "modify_transfer_action_id"


def _is_current(ctx: ToolContext, old: PendingAction) -> bool:
    seq = action_created_seq()
    latest_id, created = ctx.db.execute(select(PendingAction.id, seq).where(
        PendingAction.user_id == ctx.user_id, PendingAction.session_id == ctx.session.id,
    ).order_by(PendingAction.created_at.desc(), seq.desc().nulls_last()).limit(1)).one()
    if latest_id != old.id:
        return False
    # 理财问卷和推荐卡没有 PendingAction，也会接管金额追问。
    replies = ctx.db.scalars(select(AuditLog.payload["cards"]).where(
        AuditLog.session_id == ctx.session.id, AuditLog.event_type == "assistant_reply", AuditLog.id > (created or 0),
    ))
    return not any(kind in ("wealth_quiz", "wealth_recommend") for cards in replies for kind in cards or [])


def _target(ctx: ToolContext, pending: list[PendingAction], hint: str) -> PendingAction | None:
    if not hint:
        return pending[0] if _is_current(ctx, pending[0]) else None
    accounts = {c.account_no for c in resolve_payee(ctx.db, ctx.user_id, hint)}
    matches = [a for a in pending if a.args["account_no"] in accounts
               or hint in (a.display.get("fields", {}).get("payee"), a.args.get("payee_name"))]
    if len({a.args["account_no"] for a in matches}) == 1:
        return matches[0]
    return None


def handle(ctx: ToolContext, text: str) -> ToolResult | None:
    pending = pending_transfers(ctx)
    state = dict(ctx.session.state or {})
    question = state.pop(_QUESTION, None)
    if question:
        question_hint = state.pop("modify_transfer_payee_hint", "")
        ctx.session.state = state
    if not pending or _OTHER.search(text):
        return None

    phrase = text.strip().rstrip("吧呀啊啦呢哦，,。！？!? ").strip()
    if question and (amount := parse_amount(phrase)) is not None:
        old = _target(ctx, pending, question_hint)
        return modify_amount(ctx, old, amount) if old and old.id == question else None

    hint = ""
    if named := _PAYEE.match(phrase):
        hint = named[1]
        phrase = phrase[named.end():].lstrip("，, ")
    short = "".join(c for c in phrase if not c.isspace() and not unicodedata.category(c).startswith("P"))
    short = short.lstrip("嗯哦").rstrip("吧呀啊啦呢哦～~")
    if len(hint + short) <= 10 and _CANCEL.fullmatch(short):
        if old := _target(ctx, pending, hint):
            void_transfer(ctx, old, "verbal_cancel")
            name = old.display["fields"]["payee"]
            msg = f"已取消给{name}转{fmt_yuan(old.args['amount_fen'])}元，没有扣款。"
            return ToolResult({"status": "cancelled"}, {**notice_card(msg), "void_action_ids": [old.id],
                                                       "void_reason": "已取消，没有扣款"})
    elif short in _ASK_AMOUNT:
        if old := _target(ctx, pending, hint):
            ctx.session.state = {**state, _QUESTION: old.id, "modify_transfer_payee_hint": hint}
            return ToolResult({"status": "need_amount"}, notice_card("要改成多少？"))
    elif change := _MODIFY.match(phrase):
        amount = parse_amount(phrase[change.end():])
        if amount is not None and (old := _target(ctx, pending, hint)):
            return modify_amount(ctx, old, amount)
    return None
