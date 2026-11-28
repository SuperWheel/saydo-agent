"""被第三方催促转账时，先核实来源，再向用户确认缺少的收款对象。"""

import re

from ..cards import notice_card
from ..core_mock import phone_directory
from ..nlu import fraud, normalize_hint, parse_amount, resolve_payee, rule_intent
from ..nlu.transfer import phones_in, replace_phone_numbers
from ..tools import ToolContext, ToolResult
from ..tools.transfer import propose

_KIND = "verify_transfer_payee"
_WARNING = "这可能是冒充领导或熟人的诈骗。请先用原来保存的电话联系本人，核实付款要求和收款账户。"
_CONTINUE = {"继续", "继续办理", "继续转账", "我想继续", "我想继续办理"}
_CANCEL = {"取消", "算了", "不转了", "不用了", "先不转了"}


def _notice(text: str) -> ToolResult:
    return ToolResult({"status": "verify_payee"}, notice_card(text, "warning"))


def handle(ctx: ToolContext, text: str) -> ToolResult | None:
    state = dict(ctx.session.state or {})
    question = state.get("pending_question") or {}
    pending = question.get("kind") == _KIND
    suspect = "冒充领导或熟人" in fraud.scan([text]).hits
    if not pending and not suspect:
        return None

    if pending:
        phrase = text.strip().rstrip("。！？!?")
        if phrase in _CONTINUE:
            return _notice("请告诉我收款人的称呼或完整手机号。")
        state.pop("pending_question")
        ctx.session.state = state
        if phrase in _CANCEL:
            return _notice("已取消这次转账请求。")
        if not suspect:
            # 只认用户直接给出的收款标识，避免把提问或否定句中提到的人当作收款人。
            hint = re.sub(r"^(?:收款人是|转给|给)", "", phrase)
            name = normalize_hint(hint)
            names = {name, name.removeprefix("我的").removeprefix("我")}
            contacts = resolve_payee(ctx.db, ctx.user_id, hint)
            exact = any(names.intersection([c.name, c.relation, c.note, *c.aliases]) for c in contacts)
            phones = phones_in(hint)
            if exact or (phones and re.sub(r"[\s-]", "", hint) in phones):
                result = propose(ctx, payee_hint=hint, amount_fen=question.get("amount_fen"))
                return _notice("要转多少钱？") if result.data["status"] == "need_amount" else result
            return None

    # 只有绑定在收款位置的号码才可用于提议。来电号码可能属于发送指令的人。
    phones = phones_in(text)
    placeholder = "此手机号码"
    intent = rule_intent(replace_phone_numbers(text, placeholder) if phones else text)
    slots = intent.slots if intent.intent == "transfer" else {}
    hint = slots.get("payee_hint", "")
    if phones:
        if hint == placeholder and len(phones) == 1:
            contacts = resolve_payee(ctx.db, ctx.user_id, phones[0])
            if len(contacts) == 1 or (not contacts and phone_directory.lookup(phones[0])):
                return None
    elif hint and len(resolve_payee(ctx.db, ctx.user_id, hint)) == 1:
        return None
    ctx.session.state = {**state, "pending_question": {
        "kind": _KIND, "amount_fen": parse_amount(slots.get("amount_text", "")),
    }}
    return _notice(_WARNING + "核实后如仍需办理，可以说“继续办理”。")
