"""被第三方催促转账时，先核实来源，再向用户确认缺少的收款对象。"""

import re

from sqlalchemy import select

from ..cards import notice_card
from ..core_mock import phone_directory
from ..models import ChatMessage
from ..nlu import fraud, normalize_hint, parse_amount, resolve_payee, rule_intent
from ..nlu.transfer import phones_in, replace_phone_numbers
from ..tools import ToolContext, ToolResult
from ..tools.bank import get_balance
from ..tools.bill import rule_turn as bill_query
from ..tools.transfer import cancel_transfer_question, propose

_KIND = "verify_transfer_payee"
_WARNINGS = {
    "冒充领导或熟人": "这可能是冒充领导或熟人的诈骗。请先用原来保存的电话联系本人，核实付款要求和收款账户。",
    "网恋与交友投资": "这可能是网恋与交友投资诈骗。请暂停付款，自行通过官方渠道核实投资平台和收款账户。",
}
_DIRECTED_TRANSFER = re.compile(
    r"(?:[让叫催要请托喊]我|要求我?|我要|我想|我准备|帮我)[^，,。；;！？!?\n]{0,24}?"
    r"(?:转[账帐钱款给到入本\d零一二两三四五六七八九十百千万]|汇[款钱给到入]|打[款钱]|垫[款付钱]|入金|充值|付款)"
)
_READ_REQUEST = re.compile(r"^(?:我|现在|想|只|仅|先|要|请|帮我|麻烦)*(?:查|看|核对)")
_CONTINUE = {"继续", "继续办理", "继续转账", "我想继续", "我想继续办理"}
_CANCEL = {"取消", "算了", "不转了", "不用了", "先不转了"}


def _notice(text: str) -> ToolResult:
    return ToolResult({"status": "verify_payee"}, notice_card(text, "warning"))


def handle(ctx: ToolContext, text: str) -> ToolResult | None:
    state = dict(ctx.session.state or {})
    question = state.get("pending_question") or {}
    awaiting_amount = question.get("kind") == "amount" and question.get("after_fraud_warning")
    pending = question.get("kind") == _KIND or awaiting_amount
    warnings = [_WARNINGS[hit] for hit in fraud.scan([text]).hits if hit in _WARNINGS]
    if not pending and not warnings:
        return None

    # 查询独立作答，保留同一笔预警已经核实的字段，用户仍可继续补全。
    last_clause = re.split(r"[，,。；;！？!?\n]+", text.strip().rstrip("。！？!?"))[-1].strip()
    if _READ_REQUEST.match(last_clause) or (pending and not warnings):
        query = rule_intent(last_clause)
        if query.intent == "balance":
            return get_balance(ctx)
        if query.intent.startswith("bill_"):
            return bill_query(ctx, query.intent, last_clause)

    if pending:
        phrase = text.strip().rstrip("。！？!?")
        if phrase in _CONTINUE:
            return _notice("要转多少钱？" if awaiting_amount else "请告诉我收款人的称呼或完整手机号。")
        if awaiting_amount and (amount := parse_amount(phrase)) is not None:
            ids = question.get("contact_ids", [])
            return propose(ctx, contact_id=ids[0] if len(ids) == 1 else None,
                           payee_hint=question.get("phone") or question.get("payee_hint", ""), amount_fen=amount)
        clauses = [part.strip() for part in re.split(r"[，,。；;]+", phrase) if part.strip()]
        if clauses and all(part in _CANCEL for part in clauses):
            cancel_transfer_question(ctx, question)
            return _notice("已取消这次转账请求。")
        if not warnings:
            # 只认用户直接给出的收款标识，避免把提问或否定句中提到的人当作收款人。
            hint = re.sub(r"^(?:收款人是|转给|给)", "", phrase)
            name = normalize_hint(hint)
            names = {name, name.removeprefix("我的").removeprefix("我")}
            contacts = resolve_payee(ctx.db, ctx.user_id, hint)
            exact = any(names.intersection([c.name, c.relation, c.note, *c.aliases]) for c in contacts)
            phones = phones_in(hint)
            if exact or (phones and re.sub(r"[\s-]", "", hint) in phones):
                result = propose(ctx, payee_hint=hint, amount_fen=question.get("amount_fen"))
                if result.data["status"] == "need_amount":
                    state = dict(ctx.session.state)
                    followup = {**state["pending_question"], "after_fraud_warning": True}
                    if len(followup.get("contact_ids", [])) > 1 and not followup.get("phone"):
                        followup["payee_hint"] = hint
                    ctx.session.state = {**state, "pending_question": followup}
                    return _notice("要转多少钱？")
                return result
            # 完整转账语句交由正常入口解析；若转入候选或金额追问，继续绑定这条预警。
            if rule_intent(text).intent != "transfer":
                state.pop("pending_question", None)
                ctx.session.state = state
            return None

    # 只有绑定在收款位置的号码才可用于提议。来电号码可能属于发送指令的人。
    phones = phones_in(text)
    placeholder = "此手机号码"
    intent = rule_intent(replace_phone_numbers(text, placeholder) if phones else text)
    if intent.intent != "transfer" and not _DIRECTED_TRANSFER.search(text):
        return None
    slots = intent.slots if intent.intent == "transfer" else {}
    hint = slots.get("payee_hint", "")
    candidates = []
    if phones:
        if hint == placeholder and len(phones) == 1:
            candidates = resolve_payee(ctx.db, ctx.user_id, phones[0])
            if len(candidates) == 1 or (not candidates and phone_directory.lookup(phones[0])):
                return None
    elif hint:
        candidates = resolve_payee(ctx.db, ctx.user_id, hint)
        if len(candidates) == 1:
            return None
    source_id = ctx.db.scalar(select(ChatMessage.id).where(
        ChatMessage.session_id == ctx.session.id, ChatMessage.role == "user", ChatMessage.trace_id == ctx.trace_id))
    ctx.session.state = {**state, "pending_question": {
        "kind": _KIND, "amount_fen": parse_amount(slots.get("amount_text", "")),
        "fraud_source_id": source_id,
        "fraud_contact_ids": [c.id for c in candidates],
    }}
    return _notice("".join(warnings) + "核实后如仍需办理，可以说“继续办理”。")
