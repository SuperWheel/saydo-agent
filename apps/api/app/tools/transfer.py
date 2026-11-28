"""转账领域：查收款人、按称呼或手机号转账（含反诈识别）、AA 拆分收款。

写操作经 propose_action 生成确认卡，核身后凭执行令牌通过网关，并保留审计记录。
策略上下文（transfer_context）在当日累计之外补充：滚动 24 小时累计、拆单识别、诈骗嫌疑。
"""

import hashlib
import re
import secrets
import unicodedata
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, payments
from ..auth import actions
from ..auth.actions import PolicyEnv, base_context, propose_action
from ..cards import action_display, clarify_card, notice_card, receipt_card
from ..clock import now
from ..config import get_settings
from ..core_mock import phone_directory
from ..core_mock.ledger import LedgerError, post
from ..models import (AABill, AAShare, Account, AuditLog, Card, ChatMessage, Contact, PendingAction,
                      TaskPlan, Transaction, User)
from ..security import ownership
from ..money import fmt_yuan, parse_amount
from ..nlu import amount_from_user, fraud, narrow_payees, resolve_payee, rule_intent
from ..nlu.transfer import ME_WORDS, is_phone_hint, mask_phone, resolve_phone, split_names
from ..policy import PolicyContext, Risk, load_rules
from ..security import breaker, mask_pii
from . import ToolContext, ToolResult, bank_tool

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_COUNTED = ("pending", "awaiting_auth", "executing", "succeeded", "unknown")  # 占用额度的动作状态
_PAYEE_ORDINAL = re.compile(r"(?:就选|我选|我要|选|就|要)?\s*(?:第\s*([0-9零〇一二两三四五六七八九十百千]{1,8})\s*(?:个|位)|最后一?(?:个|位))")
_PAYEE_DECLINE = {"都不是", "都不对", "以上都不是", "这几个都不是"}
_PAYEE_EXPIRED = "这个选项已经失效，请重新说一下要做什么。"


def _contact_view(c: Contact) -> dict:
    return {"name": c.masked_name, "bank": c.bank, "tail": c.tail, "note": c.note or c.relation or "",
            "known_payee": c.first_transfer_at is not None}


def _set_question(ctx: ToolContext, question: dict | None) -> None:
    state = dict(ctx.session.state or {})
    if question:
        previous = state.get("pending_question") or {}
        if previous.get("fraud_source_id"):
            question["fraud_source_id"] = previous["fraud_source_id"]
            question["fraud_contact_ids"] = sorted(set(previous.get("fraud_contact_ids", []))
                                                   | set(previous.get("contact_ids", [])))
        state["pending_question"] = question
    else:
        state.pop("pending_question", None)
    ctx.session.state = state  # 整体赋值，JSON 列才会被识别为已修改


def cancel_transfer_question(ctx: ToolContext, question: dict) -> None:
    """取消未出卡的预警，只登记其消息 ID 与已涉及的收款对象。"""
    _set_question(ctx, None)
    if question.get("fraud_source_id") and not (question.get("phone") and not question.get("contact_ids")):
        ctx.session.state = {**ctx.session.state, "closed_fraud_consultation": {
            "source_id": question["fraud_source_id"],
            "contact_ids": sorted(set(question.get("fraud_contact_ids", [])) | set(question.get("contact_ids", []))),
        }}


def _payee_reply_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip().rstrip("，,。.!！?？吧呀啊呢 ")


def _payee_snapshot(contact: Contact) -> str:
    # 尾号相同也可能换了完整账户，只在会话中保存用于比较的摘要。
    fields = [contact.name, contact.account_no, contact.bank, contact.note, contact.relation]
    return hashlib.sha256(audit.canonical(fields).encode()).hexdigest()


def _phone_contacts(ctx: ToolContext, phone: str) -> list[Contact]:
    return list(ctx.db.scalars(select(Contact).where(Contact.user_id == ctx.user_id,
                                                     Contact.status == "active", Contact.phone == phone)
                               .order_by(Contact.id)))


def _show_payee_question(ctx: ToolContext, candidates: list[Contact], *, amount_fen: int, memo: str,
                         lookup: dict, prompt: str = "") -> ToolResult:
    ids = [c.id for c in candidates]
    question_id = secrets.token_hex(8)
    _set_question(ctx, {"kind": "payee", "contact_ids": ids, "contact_snapshots": [_payee_snapshot(c) for c in candidates],
                        "question_id": question_id, "lookup": lookup, "amount_fen": amount_fen, "memo": memo})
    by_phone = "phone" in lookup
    if by_phone:
        question = "请选择该手机号对应的收款人。"
    else:
        label = lookup["hint"] or candidates[0].name
        question = f"有 {len(ids)} 位收款人符合「{label}」，要转给哪一位？"
    options = [{"label": c.masked_name if by_phone else c.name,
                "detail": f"{c.bank} 尾号 {c.tail}" + (f" · {c.note or c.relation}" if c.note or c.relation else ""),
                "selection": {"type": "contact", "contact_id": c.id, "question_id": question_id}} for c in candidates]
    card = clarify_card(prompt + question + "可以按序号、备注或尾号回答，也可以点选。", options)
    if not prompt:
        # 在同一会话发起重选时，原候选相关的确认卡和核身随原交易作废。
        old = [a for a in pending_transfers(ctx) if a.args.get("contact_id") in ids]
        for action in old:
            void_transfer(ctx, action, "payee_reselect")
        if old:
            card.update(void_action_ids=[a.id for a in old], void_reason="已重新选择收款人，原确认卡作废")
    return ToolResult({"status": "need_clarification", "candidates": [_contact_view(c) for c in candidates]}, card)


def answer_payee_question(ctx: ToolContext, text: str = "", *, selection: dict | None = None,
                          redisplay: bool = False) -> ToolResult | None:
    """文字与点选共用本会话最近出示的快照，名单变化时先出新卡，再接受下一次选择。"""
    phrase = _payee_reply_text(text)
    ordinal = _PAYEE_ORDINAL.fullmatch(phrase)
    decline = phrase in _PAYEE_DECLINE
    if selection is None and not (ordinal or decline or redisplay) and rule_intent(text).intent != "unknown":
        return None
    if ((ctx.session.state or {}).get("pending_question") or {}).get("kind") != "payee":
        return None
    # 序号和点选只能消费一次追问。刷新并锁住会话状态，避免两次并发回答使用同一份快照。
    ctx.db.refresh(ctx.session, attribute_names=["state"], with_for_update={"key_share": True})
    question = (ctx.session.state or {}).get("pending_question") or {}
    if question.get("kind") != "payee":
        return None
    if decline and selection is None:
        cancel_transfer_question(ctx, question)
        return ToolResult({"status": "payee_declined"}, notice_card("已取消这次选择。请补充收款人的手机号、备注或账户尾号。"))

    ids = question["contact_ids"]
    contact_id = selection.get("contact_id") if selection is not None else None
    if selection is not None and (type(contact_id) is not int or contact_id not in ids):
        return ToolResult({"status": "pick_expired"}, notice_card(_PAYEE_EXPIRED, "warning"))
    lookup = question.get("lookup")
    if lookup is None:
        if selection is None and not (ordinal or redisplay):
            return None
        _set_question(ctx, None)
        return ToolResult({"status": "pick_expired"}, notice_card("原选择已经失效，请重新发起转账，核对最新的收款人名单。", "warning"))

    candidates = _phone_contacts(ctx, lookup["phone"]) if "phone" in lookup else resolve_payee(ctx.db, ctx.user_id, lookup["hint"])
    by_id = {c.id: c for c in candidates}
    displayed = [by_id[i] for i in ids if i in by_id]
    changed = set(ids) != by_id.keys() or [_payee_snapshot(c) for c in displayed] != question.get("contact_snapshots")
    if selection is None and not (ordinal or redisplay):
        if re.search(r"不是|不要|不选|排除", phrase):
            return None
        previous = displayed
        if changed:
            previous = list(ctx.db.scalars(select(Contact).where(Contact.user_id == ctx.user_id, Contact.id.in_(ids))))
        matches = narrow_payees(previous, phrase, keep_unmatched=False)
        if len(matches) != 1:
            return None
        contact_id = matches[0].id

    params = {"amount_fen": question["amount_fen"], "memo": question.get("memo", ""), "lookup": lookup}
    if changed:
        if candidates:
            return _show_payee_question(ctx, candidates, **params, prompt="收款人名单或资料已更新，请重新选择。")
        _set_question(ctx, None)
        return ToolResult({"status": "payee_changed"}, notice_card("收款人名单已更新，请补充手机号或备注后重新发起转账。", "warning"))
    if selection is not None and selection.get("question_id") != question.get("question_id"):
        return _show_payee_question(ctx, displayed, **params, prompt="原选择已失效，请在最新名单里重新选择。")
    if ordinal:
        number = ordinal[1]
        rank = (parse_amount(number) or 0) // 100 if number else len(ids)
        if not 1 <= rank <= len(ids):
            return _show_payee_question(ctx, displayed, **params, prompt=f"请选第 1 到第 {len(ids)} 位。")
        contact_id = ids[rank - 1]
    if contact_id is None:
        return _show_payee_question(ctx, displayed, **params, prompt="请核对收款人。")

    result = _propose_to(ctx, amount_fen=params["amount_fen"], memo=params["memo"], contact=by_id[contact_id])
    result.data["contact_id"] = contact_id
    return result


def _rule(rule_id: str) -> dict | None:
    return next((r for r in load_rules()["rules"] if r["id"] == rule_id and r.get("enabled", True)), None)


def _saved_contact(db: Session, user_id: int, account_no: str) -> Contact | None:
    return db.scalars(select(Contact).where(Contact.user_id == user_id, Contact.account_no == account_no,
                                           Contact.status == "active")).first()


def _debit_account(db: Session, user_id: int) -> Account:
    return db.scalars(select(Account).where(Account.user_id == user_id, Account.kind == "debit")).one()


def _payment_card(db: Session, account: Account | None, card_id: int | None) -> Card | None:
    if account is None:
        return None
    if card_id is not None:
        card = db.get(Card, card_id)
        return card if card and card.account_id == account.id else None
    # 兼容未记录付款卡的旧动作，沿用活期账户登记的主卡。
    return db.scalars(select(Card).where(Card.account_id == account.id, Card.kind == "debit",
                                         Card.card_no.endswith(account.card_tail)).order_by(Card.id)).first()


# ---------- 查收款人 ----------

@bank_tool(
    name="contact.search", domain="transfer", base_risk=Risk.GREEN,
    description="在用户已保存的收款人里查找，返回脱敏信息。只用于查看收款人；要转账请直接调用 transfer_propose。",
    capability="查看已保存的收款人",
    parameters={"type": "object", "properties": {
        "hint": {"type": "string", "description": "收款人称呼或姓名，照抄用户原话，如「我妈」「张伟」"},
    }, "required": ["hint"]},
)
def search_contacts(ctx: ToolContext, hint: str) -> ToolResult:
    return ToolResult({"candidates": [_contact_view(c) for c in resolve_payee(ctx.db, ctx.user_id, hint)]})


# ---------- 转账提议 ----------

@bank_tool(
    name="transfer.propose", domain="transfer", base_risk=Risk.GREEN,
    description="为一笔转账生成确认卡交给用户；收款人可以是称呼、姓名或手机号。查找收款人、同名时出选择卡都由它完成，"
                "不需要先调 contact_search。只生成待确认动作，不会转账；风险等级和是否需要验证由系统决定。",
    capability="给收款人或手机号转账", examples=("给我妈转500",),
    parameters={"type": "object", "properties": {
        "payee_hint": {"type": "string", "description": "收款人称呼、姓名或手机号，照抄用户原话，如「我妈」「张伟」「房东」"
                                                        "「139****5678」（手机号已脱敏，原样照抄即可）"},
        "amount_text": {"type": "string", "description": "金额，照抄用户原话，如「500」「两千五」「1.5w」，不要换算"},
        "memo": {"type": "string", "description": "转账备注，用户说了才填"},
    }, "required": ["payee_hint", "amount_text"]},
)
def propose_transfer(ctx: ToolContext, payee_hint: str, amount_text: str, memo: str | None = None) -> ToolResult:
    # 模型可以理解新转账。对上一次追问的回答只使用用户原话和服务端快照。
    text = ctx.user_texts[0] if ctx.user_texts else ""
    if rule_intent(text).intent == "unknown":
        if result := answer_payee_question(ctx, text, redisplay=True):
            return result
        phrase = _payee_reply_text(text)
        if _PAYEE_ORDINAL.fullmatch(phrase) or phrase in _PAYEE_DECLINE:
            return ToolResult({"status": "pick_expired"}, notice_card(_PAYEE_EXPIRED, "warning"))
    return propose(ctx, payee_hint=payee_hint, amount_text=amount_text, memo=memo)


def propose(ctx: ToolContext, *, payee_hint: str = "", amount_text: str = "", memo: str | None = None,
            contact_id: int | None = None, amount_fen: int | None = None) -> ToolResult:
    """模型、规则兜底、澄清选择三个入口共用的转账提议逻辑。"""
    db = ctx.db
    memo = mask_pii(_CTRL.sub("", (memo or "").strip()))[:20]
    if amount_fen is None and amount_text:
        amount_fen = parse_amount(amount_text)
        if amount_fen is not None and not amount_from_user(amount_fen, ctx.user_texts):
            audit.record(db, ctx.trace_id, "provenance_reject", {"field": "amount", "amount_text": amount_text},
                         ctx.session.id)
            return ToolResult({"status": "amount_not_from_user", "message": "金额必须来自用户原话，请向用户确认金额"},
                              notice_card("请再说一下要转多少钱。", "warning"))

    if contact_id is None and is_phone_hint(payee_hint):
        return _propose_by_phone(ctx, payee_hint, amount_fen, memo)
    if contact_id is not None:
        c = db.get(Contact, contact_id)
        candidates = [c] if c and c.user_id == ctx.user_id and c.status == "active" else []
    else:
        candidates = resolve_payee(db, ctx.user_id, payee_hint)
    if not candidates:
        return ToolResult({"status": "payee_not_found", "hint": payee_hint},
                          notice_card(f"没有在你的收款人里找到「{payee_hint}」。可以换个称呼，或者直接说对方的手机号。", "warning"))
    if amount_fen is None:
        _set_question(ctx, {"kind": "amount", "contact_ids": [c.id for c in candidates], "memo": memo})
        return ToolResult({"status": "need_amount", "candidates": [_contact_view(c) for c in candidates]})
    if len(candidates) > 1:
        return _show_payee_question(ctx, candidates, amount_fen=amount_fen, memo=memo, lookup={"hint": payee_hint})
    return _propose_to(ctx, amount_fen=amount_fen, memo=memo, contact=candidates[0])


def _propose_by_phone(ctx: ToolContext, hint: str, amount_fen: int | None, memo: str) -> ToolResult:
    """F-TR-02：按手机号查绑定账户。模型和审计只见脱敏号码，完整号码从用户原话里还原（来源校验）。"""
    phones = resolve_phone(hint, ctx.user_texts)
    if len(phones) > 1:
        return ToolResult({"status": "phone_ambiguous", "message": "用户提到了多个尾号相同的手机号，请让用户说完整号码"},
                          notice_card("你提到的几个手机号尾号相同，请说一下要转给哪个完整号码。", "warning"))
    if not phones:
        audit.record(ctx.db, ctx.trace_id, "provenance_reject", {"field": "phone", "hint": mask_pii(hint)}, ctx.session.id)
        return ToolResult({"status": "phone_not_from_user", "message": "手机号必须来自用户原话，请让用户再说一遍完整号码"},
                          notice_card("请再说一遍收款人的完整手机号。", "warning"))
    phone = phones[0]
    contacts = _phone_contacts(ctx, phone)
    if len(contacts) > 1 and amount_fen is None:
        _set_question(ctx, {"kind": "amount", "contact_ids": [], "phone": mask_phone(phone), "memo": memo})
        return ToolResult({"status": "need_amount", "phone": mask_phone(phone)})
    if len(contacts) > 1:
        return _show_payee_question(ctx, contacts, amount_fen=amount_fen, memo=memo, lookup={"phone": phone})
    if contacts:
        contact = contacts[0]
        if amount_fen is None:
            _set_question(ctx, {"kind": "amount", "contact_ids": [contact.id], "memo": memo})
            return ToolResult({"status": "need_amount", "payee": contact.masked_name})
        return _propose_to(ctx, amount_fen=amount_fen, memo=memo, contact=contact, phone=phone)
    b = phone_directory.lookup(phone)
    if b is None:
        return ToolResult({"status": "phone_not_registered", "phone": mask_phone(phone)},
                          notice_card(f"手机号 {mask_phone(phone)} 没有绑定可收款的账户，请核对号码。", "warning"))
    contact = _saved_contact(ctx.db, ctx.user_id, b.account_no)
    if amount_fen is None:
        _set_question(ctx, {"kind": "amount", "contact_ids": [], "phone": mask_phone(phone), "memo": memo})
        return ToolResult({"status": "need_amount", "phone": mask_phone(phone), "payee": b.masked_name})
    return _propose_to(ctx, amount_fen=amount_fen, memo=memo, contact=contact, binding=b, phone=phone)


def action_created_seq():
    # 业务时钟精确到秒，同秒按创建审计的先后排序。
    return select(AuditLog.id).where(
        AuditLog.trace_id == PendingAction.trace_id, AuditLog.event_type == "action_created",
        AuditLog.payload["action_id"].as_string() == PendingAction.id,
    ).scalar_subquery()


def pending_transfers(ctx: ToolContext, *, account_no: str | None = None, across_sessions: bool = False) -> list[PendingAction]:
    """独立待确认转账，最新的在前。只有重说时跨会话匹配。"""
    from ..agent.planner import ACTIVE as active_plans

    stmt = select(PendingAction).where(
        PendingAction.user_id == ctx.user_id,
        PendingAction.tool == "transfer.create", PendingAction.status.in_(actions.ACTIVE), PendingAction.expires_at > now(),
        func.nullif(PendingAction.args["schedule_id"].as_string(), "").is_(None),
    )
    if not across_sessions:
        stmt = stmt.where(PendingAction.session_id == ctx.session.id)
    if account_no is not None:
        stmt = stmt.where(PendingAction.args["account_no"].as_string() == account_no)
    elif not ctx.db.scalar(select(stmt.exists())):
        return []  # 本会话没有待处理的卡，普通聊天无需锁住用户。
    # PostgreSQL 的 FOR NO KEY UPDATE 让重说互斥，也兼容新会话外键持有的 KEY SHARE。
    ctx.db.scalar(select(User.id).where(User.id == ctx.user_id).with_for_update(read=False, key_share=True))
    rows = ctx.db.scalars(stmt.order_by(
        PendingAction.created_at.desc(), action_created_seq().desc().nulls_last(),
    ).with_for_update()).all()
    if not rows:
        return []
    plans = ctx.db.scalars(select(TaskPlan.steps).where(TaskPlan.user_id == ctx.user_id,
                                                        TaskPlan.status.in_(active_plans)))
    owned = {step.get("action_id") for steps in plans for step in steps}
    return [a for a in rows if a.id not in owned]


def void_transfer(ctx: ToolContext, old: PendingAction, reason: str) -> None:
    actions.cancel(ctx.db, action_id=old.id, user_id=ctx.user_id)
    audit.record(ctx.db, ctx.trace_id, "action_voided", {"action_id": old.id, "reason": reason}, ctx.session.id)


def modify_amount(ctx: ToolContext, old: PendingAction, amount_fen: int) -> ToolResult:
    args = old.args
    binding = None
    if args.get("contact_id") is not None:
        contact = ctx.db.get(Contact, args["contact_id"])
        if (not contact or contact.user_id != ctx.user_id or contact.status != "active"
                or contact.account_no != args["account_no"]):
            return ToolResult({"status": "payee_changed"}, notice_card("收款人信息已变化，请核对后重新发起转账。", "warning"))
    else:
        binding = phone_directory.by_account(args["account_no"])
        if not binding or binding.name != args.get("payee_name"):
            return ToolResult({"status": "payee_changed"}, notice_card("收款账户校验失败，请核对后重新发起转账。", "warning"))
        contact = _saved_contact(ctx.db, ctx.user_id, binding.account_no)
    return _propose_to(ctx, amount_fen=amount_fen, memo=args.get("memo", ""), contact=contact, binding=binding,
                       phone=old.display.get("fields", {}).get("phone"), void_reason="verbal_modify")


def _propose_to(ctx: ToolContext, *, amount_fen: int, memo: str, contact: Contact | None = None,
                binding: phone_directory.PhoneBinding | None = None, phone: str | None = None,
                void_reason: str = "resay") -> ToolResult:
    """收款人已确定：组织参数、识别诈骗话术、生成确认卡。contact 为空表示按手机号查到的新收款人。"""
    db = ctx.db
    source_id = None
    if void_reason == "resay":
        source_id = ((ctx.session.state or {}).get("pending_question") or {}).get("fraud_source_id")
        _set_question(ctx, None)
    acct = _debit_account(db, ctx.user_id)
    mandate = payments.active_mandate(db, ctx.user_id) if payments.known_family_payee(contact, ctx.user_id) else None
    source = _payment_card(db, acct, mandate.card_id if mandate else None)
    if source is None and mandate is not None:
        source = _payment_card(db, acct, None)
    if contact is not None:
        name, bank, account_no = contact.masked_name, contact.bank, contact.account_no
        args = {"from_account_id": acct.id, "contact_id": contact.id, "account_no": account_no,
                "amount_fen": amount_fen, "memo": memo}
        view = _contact_view(contact)
    else:
        name, bank, account_no = binding.masked_name, binding.bank, binding.account_no
        args = {"from_account_id": acct.id, "contact_id": None, "account_no": account_no, "payee_name": binding.name,
                "bank": bank, "amount_fen": amount_fen, "memo": memo}
        view = {"name": name, "bank": bank, "tail": account_no[-4:], "note": "", "known_payee": False}
    if original := _unsettled_transfer(db, ctx.user_id, args):
        return ToolResult({"status": "unknown", "action_id": original.id}, _unsettled_receipt(original))
    if source is not None:
        args["from_card_id"] = source.id
    tail = account_no[-4:]

    hits = _fraud_hits(ctx, amount_fen=amount_fen, account_no=account_no, contact=contact, source_id=source_id)
    if hits:
        args["fraud_hits"] = hits  # 进 digest：执行前重新校验时诈骗嫌疑还在

    rows = [["收款人", name]]
    if phone:
        rows.append(["手机号", mask_phone(phone)])
    rows.append(["收款银行", f"{bank} · 尾号 {tail}"])
    if source is not None:
        rows.append(["付款卡", payments.card_label(source)])
    if contact is None:
        rows.append(["说明", "按手机号查到的新收款人，请核对户名；转账成功后会保存到收款人"])
    if memo:
        rows.append(["备注", memo])
    fields = {"payee": name, "bank": bank, "tail": tail, "memo": memo}
    if phone:
        fields["phone"] = mask_phone(phone)
    display = action_display(title="转账确认", verb="转账", amount_fen=amount_fen, rows=rows,
                             summary=f"向{name}（尾号{tail}）转账{fmt_yuan(amount_fen)}元", fields=fields)
    data = {**view, "amount_yuan": fmt_yuan(amount_fen)}
    if phone:
        data["phone"] = mask_phone(phone)
    if hits:
        display["warning"] = data["fraud_warning"] = fraud.warning(hits)
        data["cooling_off_s"] = (_rule("anti_fraud") or {}).get("cooling_off_s", 0)
        data["note_fraud"] = "请用一句话提醒用户这笔转账疑似诈骗、先核实对方身份，不要催用户确认。"
    return _propose_transfer_action(ctx, args, display, data, void_reason)


def _propose_transfer_action(ctx: ToolContext, args: dict, display: dict, data: dict, reason: str) -> ToolResult:
    db = ctx.db
    old = pending_transfers(ctx, account_no=args["account_no"], across_sessions=reason == "resay")
    if not old:
        return propose_action(ctx, tool="transfer.create", args=args, display=display, data=data)
    if blocked := breaker.check_propose(ctx, "transfer.create", args, data):
        return blocked
    with db.begin_nested() as sp:
        for action in old:
            void_transfer(ctx, action, reason)
        result = propose_action(ctx, tool="transfer.create", args=args, display=display, data=data)
        if result.card and result.card.get("action_id") and (
                result.card["type"] == "confirm" or result.data["status"] == "payment_agreement_required"):
            result.card.update(void_action_ids=[a.id for a in old], void_reason="转账已重新出卡，请核对新的确认卡")
            return result
        sp.rollback()

    audit.record(db, ctx.trace_id, "action_modify_failed", {"action_ids": [a.id for a in old],
                 "reason": result.data.get("reason") or result.data["status"]}, ctx.session.id)
    return result


_SEPARATE_HOUSEHOLD = re.compile(
    r"(?:这[笔次]是|这是|现在是|另外是)?(?:另一[笔次项]|单独(?:的)?|新(?:的一笔|的|一笔))"
    r"(?:当面(?:核实|核对|确认)(?:过)?的?|给家里的|的)?(?:家用|生活费|家庭开支)"
)
_FINISHED_PREVIOUS = re.compile(r"(?:刚才|之前|上次)?(?:那笔|上一?笔)(?:咨询|转账|请求)?已(?:经)?(?:取消|结束)")
_PAYMENT_CLAUSE = re.compile(r"(?:请|帮我)?(?:给|向)(?P<payee>\w{1,16}?)转(?:账)?\s*(?P<amount>[\w.]+)")


def _independent_household_payment(ctx: ToolContext, contact: Contact | None, amount_fen: int,
                                   current: ChatMessage, closed: dict) -> bool:
    if (current.trace_id != ctx.trace_id or not payments.known_family_payee(contact, ctx.user_id)
            or amount_fen > (_rule("cumulative_outflow") or {}).get("yellow_max_fen", 0)):
        return False
    clauses = [c.strip() for c in re.split(r"[，,。；;！!]", current.content) if c.strip()]
    purpose = [c for c in clauses if _SEPARATE_HOUSEHOLD.fullmatch(c)]
    requests = [c for c in clauses if c not in purpose and not _FINISHED_PREVIOUS.fullmatch(c)]
    if not purpose or len(requests) != 1 or not (request := _PAYMENT_CLAUSE.fullmatch(requests[0])):
        return False
    hint = request["payee"]
    if (parse_amount(request["amount"]) != amount_fen or hint not in (contact.name, contact.relation, *contact.aliases)
            or resolve_payee(ctx.db, ctx.user_id, hint) != [contact]):
        return False
    involved = select(Contact.id).where(Contact.user_id == ctx.user_id, Contact.id.in_(closed["contact_ids"]),
                                        Contact.account_no == contact.account_no)
    prior_card = select(PendingAction.id).where(
        PendingAction.user_id == ctx.user_id, PendingAction.tool == "transfer.create",
        PendingAction.status.in_(actions.ACTIVE), PendingAction.expires_at > now(),
        (PendingAction.session_id == ctx.session.id) | (PendingAction.args["account_no"].as_string() == contact.account_no),
    )
    history = select(Transaction.id).join(Account).where(
        Account.user_id == ctx.user_id, Transaction.contact_id == contact.id, Transaction.direction == "out",
        Transaction.status == "succeeded", Transaction.memo.in_(("家用", "生活费", "家庭开支")),
        Transaction.created_at < current.created_at,
    )
    return bool(ctx.db.scalar(select(history.exists() & ~prior_card.exists() & ~involved.exists())))


def _fraud_hits(ctx: ToolContext, *, amount_fen: int, account_no: str, contact: Contact | None,
                source_id: int | None) -> list[str]:
    """只有已关闭咨询的原消息可以排除。其他话术及本笔已出卡的风险继续计入。"""
    messages = list(ctx.db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == ctx.session.id, ChatMessage.role == "user").order_by(ChatMessage.id.desc()).limit(30)))
    closed = (ctx.session.state or {}).get("closed_fraud_consultation")
    old = next((m for m in messages if closed and m.id == closed["source_id"]), None)
    if (old and len(fraud.scan([old.content]).hits) == 1
            and _independent_household_payment(ctx, contact, amount_fen, messages[0], closed)):
        messages = [m for m in messages if m.id != closed["source_id"]]
    if source_id and all(m.id != source_id for m in messages):
        source = ctx.db.scalar(select(ChatMessage).where(ChatMessage.id == source_id,
                               ChatMessage.session_id == ctx.session.id, ChatMessage.role == "user"))
        if source:
            messages.append(source)
    found = fraud.scan([m.content for m in messages])
    payee_known = contact is not None and contact.first_transfer_at is not None
    hits = list(found.hits)
    rule = _rule("anti_fraud")
    if rule and found.urgent and not payee_known and amount_fen > rule.get("combo_min_fen", 0):
        hits.append(fraud.COMBO)
    # 重说或刚取消的同账户红卡在冷静期中仍然受保护，即使原话已超出会话扫描窗口。
    originals = ctx.db.scalars(select(PendingAction.args).where(
        PendingAction.session_id == ctx.session.id, PendingAction.user_id == ctx.user_id,
        PendingAction.tool == "transfer.create", PendingAction.level == "RED",
        PendingAction.args["account_no"].as_string() == account_no, PendingAction.expires_at > now(),
        PendingAction.status.in_(actions.ACTIVE) | (PendingAction.display["not_before"].as_string() > now().isoformat()),
    ))
    for args in originals:
        hits.extend(args.get("fraud_hits", []))
    return list(dict.fromkeys(hits))


# ---------- 转账执行 ----------

def _recent_actions(db: Session, env: PolicyEnv, tools: list[str], window_s: int) -> list[PendingAction]:
    rows = db.scalars(select(PendingAction).where(
        PendingAction.user_id == env.user_id, PendingAction.tool.in_(tools), PendingAction.status.in_(_COUNTED),
        PendingAction.created_at >= now() - timedelta(seconds=window_s),
    )).all()
    return [a for a in rows if env.exclude is None or a.id != env.exclude.id]


def _split_suspected(db: Session, args: dict, env: PolicyEnv) -> bool:
    """拆单按原始动作窗口识别，同一收款账号的第三笔及以后才命中。"""
    amount = args["amount_fen"]
    if rule := _rule("split_evasion"):
        small = rule["small_max_fen"]
        prior = [a.args["amount_fen"] for a in _recent_actions(db, env, ["transfer.create"], rule["window_s"])
                 if a.args["account_no"] == args["account_no"] and a.args["amount_fen"] <= small]
        return amount <= small and len(prior) >= rule["min_prior"] and sum(prior) + amount > rule["sum_over_fen"]
    return False


def _unsettled_transfer(db: Session, user_id: int, args: dict) -> PendingAction | None:
    posted = select(Transaction.id).where(Transaction.idempotency_key == PendingAction.id,
                                          Transaction.status == "succeeded").exists()
    return db.scalar(select(PendingAction).where(
        PendingAction.user_id == user_id, PendingAction.tool == "transfer.create",
        PendingAction.status.in_(("executing", "unknown")), ~posted,
        PendingAction.args["from_account_id"].as_integer() == args["from_account_id"],
        PendingAction.args["account_no"].as_string() == args["account_no"],
        PendingAction.args["amount_fen"].as_integer() == args["amount_fen"],
    ).order_by(PendingAction.created_at.desc(), PendingAction.id).limit(1))


def transfer_context(db: Session, args: dict, env: PolicyEnv) -> PolicyContext:
    if args.get("contact_id") is not None:
        contact = db.get(Contact, args["contact_id"])
        changed = (contact is None or contact.user_id != env.user_id or contact.status != "active"
                   or contact.account_no != args["account_no"])
        known = not changed and contact.first_transfer_at is not None
        block = "收款人信息已变化" if changed else None
    else:  # 按手机号查到的收款人：再核一次目录，户名或账号对不上就拒绝
        b = phone_directory.by_account(args["account_no"])
        block = None if b and b.name == args.get("payee_name") else "收款账户校验失败"
        contact = _saved_contact(db, env.user_id, args["account_no"])
        known = contact is not None and contact.first_transfer_at is not None
    acct = db.get(Account, args["from_account_id"])
    source = _payment_card(db, acct, args.get("from_card_id"))
    if block is None and not payments.payable(db, source, env.user_id):
        block = "非默认授权卡或付款卡不可用"
    if block is None and env.exclude is not None:
        if breaker.expired_trip_for(db, env.exclude) is not None:
            block = "安全保护已恢复，旧交易授权已失效"
        elif _unsettled_transfer(db, env.user_id, args) is not None:
            block = "已有同一收款账号及金额的转账结果待确认，请先查询原单"
    amount = args["amount_fen"]
    ctx = base_context(db, env, tool="transfer.create", amount_fen=amount, payee_known=known,
                       block_reason=block)
    if acct is not None:
        ctx.balance_fen = acct.balance_fen
    rule = _rule("rolling_24h_outflow")
    today, rolling = payments.transfer_outflows(db, env.user_id, rule["window_s"] if rule else 0, env.exclude)
    # 保留银行累计口径，同时纳入跨日仍有效的预占和按实际入账日计算的历史动作。
    ctx.outflow_today_fen = max(ctx.outflow_today_fen, today)
    # 自然日已越线时沿用当日累计原因，避免同一金额展示两条等价提示。
    ctx.facts |= {
        "rolling_24h_over": bool(rule and rolling + amount > rule["yellow_max_fen"] >= ctx.outflow_today_fen + amount),
        "split_suspected": _split_suspected(db, args, env),
        "fraud_suspected": bool(args.get("fraud_hits")),
    }
    payments.apply_nopwd(db, args, env, ctx, contact, source_card_id=source.id if source else None)
    ctx.facts["family_transfer_waiver"] = bool(ctx.facts.get("nopwd_ok"))
    return ctx


@bank_tool(
    name="transfer.create", domain="transfer", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
    needs_payment_agreement=True,
    moves_money=True, policy_context=transfer_context, description="执行转账。只能由工具网关凭执行令牌调用。",
)
def transfer_create(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    acct = ownership.require_link(db, Account, args["from_account_id"], user_id)
    existing = ownership.replay(db, Transaction, idempotency_key, user_id)
    if existing:  # 幂等：同一个动作只会记一笔账
        if existing.account_id != acct.id:
            raise LedgerError("转出账户校验失败")
        return _transfer_result(existing, acct)
    if args.get("contact_id") is not None:
        contact = db.get(Contact, args["contact_id"])
        ok = (contact is not None and contact.user_id == user_id and contact.status == "active"
              and contact.account_no == args["account_no"])
        name, bank = (contact.name, contact.bank) if ok else ("", "")
    else:
        b = phone_directory.by_account(args["account_no"])
        ok = b is not None and b.name == args["payee_name"]
        contact, name, bank = _saved_contact(db, user_id, args["account_no"]), args["payee_name"], args["bank"]
    if not payments.payable(db, _payment_card(db, acct, args.get("from_card_id")), user_id) or not ok:
        raise LedgerError("账户或收款人校验失败")
    txn = post(db, account=acct, direction="out", amount_fen=args["amount_fen"], counterparty=name,
               contra_code=f"CLEARING:{bank}", contact_id=contact.id if contact else None, memo=args.get("memo") or None,
               category="转账", channel="agent", idempotency_key=idempotency_key)
    if contact is None:  # 按手机号首次转账成功：保存为收款人，下次按姓名也能找到
        contact = Contact(user_id=user_id, name=name, account_no=args["account_no"], bank=bank, aliases=[],
                          note="手机号转账")
        db.add(contact)
        db.flush()
        txn.contact_id = contact.id
    if contact.first_transfer_at is None:
        contact.first_transfer_at = txn.created_at
    return _transfer_result(txn, acct)


def _transfer_result(txn: Transaction, acct: Account) -> dict:
    at = f"{txn.created_at:%Y-%m-%d %H:%M:%S}"
    return {"status": "succeeded", "txn_no": txn.txn_no, "at": at, "amount_fen": txn.amount_fen,
            "payment_executed_at": txn.created_at.isoformat(),
            "balance_after_fen": acct.balance_fen,
            "receipt_rows": [["流水号", txn.txn_no], ["时间", at], ["转账后余额", f"¥{fmt_yuan(acct.balance_fen)}"]]}


def _unsettled_receipt(action: PendingAction) -> dict:
    result = {"status": "unknown", "receipt_rows": [["订单编号", action.id],
                                                    ["办理提示", "请先查询原单，请勿重复发起转账"]]}
    card = receipt_card(action, result)
    return {**card, "action_id": action.id}


def transfer_receipt(db: Session, user_id: int, action_id: str) -> dict:
    """只按动作号查询本人原单和对应流水，不重新调用付款。"""
    action = db.get(PendingAction, action_id)
    if action is None or action.user_id != user_id or action.tool != "transfer.create":
        raise LookupError("转账订单不存在")
    if action.status in ("succeeded", "failed"):
        return {**receipt_card(action, action.result), "action_id": action.id}
    if action.status in ("executing", "unknown"):
        txn = db.scalar(select(Transaction).where(
            Transaction.idempotency_key == action.id, Transaction.account_id == action.args["from_account_id"],
            Transaction.status == "succeeded",
        ))
        if txn is not None:
            result = {"status": "succeeded", "txn_no": txn.txn_no,
                      "receipt_rows": [["流水号", txn.txn_no], ["时间", f"{txn.created_at:%Y-%m-%d %H:%M:%S}"]]}
            return {**receipt_card(action, result), "action_id": action.id}
        return _unsettled_receipt(action)
    return {**notice_card("原单尚未完成转账。"), "status": action.status, "action_id": action.id}


# ---------- AA 拆分收款（F-TR-06） ----------

def split_aa(total_fen: int, n: int, *, absorb_last: bool = False) -> list[int]:
    """按分精确拆分：q = 总额 div n，r = 总额 mod n，合计恒等于总额。

    默认名单前 r 位各多 1 分（100 元 3 人 → 33.34 / 33.33 / 33.33）；absorb_last 时尾差全部算在最后一位。
    """
    q, r = divmod(total_fen, n)
    if absorb_last:
        return [q] * (n - 1) + [q + r]
    return [q + 1 if i < r else q for i in range(n)]


def plan_aa(total_fen: int, names: list[str], *, include_me: bool, me_absorbs: bool) -> tuple[list[list], str, str]:
    """返回 (份额 [[称呼, 分, 是否本人], ...], 尾差说明, 尾差规则)。名单按用户说的顺序，用户本人排最后。"""
    people = [*names, *(["你"] if include_me else [])]
    n = len(people)
    q, r = divmod(total_fen, n)
    if me_absorbs and not include_me:  # 本人不分摊但愿意承担尾差：每人只收 q，零头不收
        amounts = [q] * n
    else:
        amounts = split_aa(total_fen, n, absorb_last=me_absorbs)
    shares = [[p, a, include_me and i == n - 1] for i, (p, a) in enumerate(zip(people, amounts))]
    base = f"{fmt_yuan(total_fen)} 元 ÷ {n} 人 = 每人 {fmt_yuan(q)} 元"
    if r == 0:
        return shares, base + "，正好除尽，没有尾差", "front"
    if me_absorbs:
        return shares, base + f"，余 {fmt_yuan(r)} 元由你承担", "initiator"
    each = "各" if r > 1 else ""
    return shares, base + f"，余 {fmt_yuan(r)} 元按名单顺序由{'、'.join(people[:r])}{each}多付 0.01 元", "front"


def _clean_name(raw: str) -> str:
    return mask_pii(_CTRL.sub("", raw.strip()))[:10]


@bank_tool(
    name="aa.propose", domain="transfer", base_risk=Risk.GREEN,
    description="AA 拆分收款：按「分」精确拆分总额并生成确认卡，用户确认后向其他参与人发送收款请求。"
                "只生成待确认动作；拆分金额和尾差由系统计算，不要自己算。",
    capability="AA 拆分收款", examples=("昨晚火锅856，我和小王、小李、小张AA",),
    parameters={"type": "object", "properties": {
        "total_text": {"type": "string", "description": "总金额，照抄用户原话，如「856」「两百」，不要换算"},
        "participants": {"type": "string", "description": "除用户本人以外的参与人，照抄用户原话，用顿号分隔，如「小王、小李、小张」"},
        "include_me": {"type": "boolean", "description": "用户本人是否也分摊一份，默认 true；用户说自己不参与时填 false"},
        "me_absorb_remainder": {"type": "boolean", "description": "用户说「尾差我来出」「零头算我的」时填 true"},
        "title": {"type": "string", "description": "事由，如「火锅」「打车」，用户没说就不填"},
    }, "required": ["total_text", "participants"]},
)
def propose_aa(ctx: ToolContext, total_text: str, participants: str, include_me: bool = True,
               me_absorb_remainder: bool = False, title: str | None = None) -> ToolResult:
    total = parse_amount(total_text) if total_text else None
    if total is None:
        return ToolResult({"status": "need_amount"}, notice_card("这次 AA 一共多少钱？"))
    if not amount_from_user(total, ctx.user_texts):
        audit.record(ctx.db, ctx.trace_id, "provenance_reject", {"field": "amount", "amount_text": total_text}, ctx.session.id)
        return ToolResult({"status": "amount_not_from_user", "message": "金额必须来自用户原话，请向用户确认金额"},
                          notice_card("请再说一下这次 AA 一共多少钱。", "warning"))
    names = [n for n in (_clean_name(x) for x in split_names(participants)) if n and n not in ME_WORDS]
    if not names:
        return ToolResult({"status": "need_participants"}, notice_card("要和哪几位 AA？请说一下他们的称呼。"))
    if missing := [n for n in names if not any(n in t for t in ctx.user_texts)]:
        audit.record(ctx.db, ctx.trace_id, "provenance_reject", {"field": "participants", "names": missing}, ctx.session.id)
        return ToolResult({"status": "participant_not_from_user", "message": "参与人必须来自用户原话"},
                          notice_card("请再说一下要和哪几位 AA。", "warning"))
    if len(set(names)) != len(names):
        return ToolResult({"status": "duplicate_participants"}, notice_card("参与人里有重名，请用不同的称呼区分。", "warning"))
    n = len(names) + include_me
    if n < 2 or len(names) > 20:
        return ToolResult({"status": "bad_participants"}, notice_card("AA 需要 2 到 21 人分摊。", "warning"))
    if total < n:
        return ToolResult({"status": "amount_too_small"}, notice_card("金额太小，不够每人分到 1 分钱。", "warning"))

    title = _clean_name(title or "")
    shares, rule_text, rule = plan_aa(total, names, include_me=include_me, me_absorbs=me_absorb_remainder)
    collect = sum(a for _, a, me in shares if not me)
    rows = ([["事由", title]] if title else []) + [["总额", f"¥{fmt_yuan(total)}"]]
    rows += [["你自己", f"¥{fmt_yuan(a)}（自付，不发起收款）"] if me else [p, f"¥{fmt_yuan(a)}"] for p, a, me in shares]
    rows += [["尾差", rule_text], ["收款", f"确认后向 {len(names)} 人发送收款请求，共 ¥{fmt_yuan(collect)}"]]
    display = action_display(
        title="AA 收款确认", verb="发起 AA 收款", rows=rows,
        summary=f"向{'、'.join(names)}发起{f'「{title}」' if title else ''}AA 收款，共{fmt_yuan(collect)}元",
        fields={"total_fen": total, "shares": shares, "rule": rule, "rule_text": rule_text},
    )
    args = {"title": title, "total_fen": total, "remainder_rule": rule, "shares": shares}
    data = {"title": title, "total_yuan": fmt_yuan(total), "collect_yuan": fmt_yuan(collect), "rule": rule_text,
            "shares": [{"name": p, "amount_yuan": fmt_yuan(a), "is_me": me} for p, a, me in shares]}
    return propose_action(ctx, tool="aa.create", args=args, display=display, data=data)


@bank_tool(
    name="aa.create", domain="transfer", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
    description="创建 AA 收款单并向参与人发送收款请求。只能由工具网关凭执行令牌调用。",
)
def aa_create(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    bill_id = "AA" + idempotency_key.removeprefix("A")
    bill = db.get(AABill, bill_id)
    if bill is not None and bill.user_id != user_id:
        raise ownership.OwnershipError(AABill, bill_id)
    if bill is None:  # 幂等：同一个动作只建一张收款单
        bill = AABill(id=bill_id, user_id=user_id, title=args["title"], total_fen=args["total_fen"],
                      remainder_rule=args["remainder_rule"], status="sent", created_at=now())
        db.add(bill)
        db.add_all([AAShare(bill_id=bill_id, seq=i, name=p, is_initiator=me, amount_fen=a, status="self" if me else "sent")
                    for i, (p, a, me) in enumerate(args["shares"])])
        db.flush()
    others = sum(1 for *_, me in args["shares"] if not me)
    return {"status": "succeeded", "bill_id": bill_id,
            "receipt_rows": [["收款单号", bill_id], ["状态", f"已向 {others} 人发送收款请求"]]}


_SHARE_LABELS = {"self": "本人", "sent": "已发送", "paid": "已付清"}
_BILL_LABELS = {"sent": "已发送", "paid": "已付清"}


def _shares(db: Session, bill: AABill) -> list[AAShare]:
    return list(db.scalars(select(AAShare).where(AAShare.bill_id == bill.id).order_by(AAShare.seq)))


def aa_card(db: Session, bill: AABill) -> dict:
    shares = _shares(db, bill)
    others = [s for s in shares if not s.is_initiator]
    return {
        "type": "aa", "bill_id": bill.id, "title": bill.title, "total": fmt_yuan(bill.total_fen),
        "status": bill.status, "status_label": _BILL_LABELS[bill.status],
        "received": fmt_yuan(sum(s.amount_fen for s in others if s.status == "paid")),
        "expected": fmt_yuan(sum(s.amount_fen for s in others)),
        "shares": [{"id": s.id, "name": "你自己" if s.is_initiator else s.name, "amount": fmt_yuan(s.amount_fen),
                    "status": s.status, "status_label": _SHARE_LABELS[s.status]} for s in shares],
        "created_at": f"{bill.created_at:%Y-%m-%d %H:%M}", "demo": get_settings().demo_mode,
    }


@bank_tool(
    name="aa.status", domain="transfer", base_risk=Risk.GREEN,
    description="查询 AA 收款进度：每位参与人是「已发送」还是「已付清」。",
    capability="查 AA 收款进度", examples=("AA收款收齐了吗",),
    parameters={"type": "object", "properties": {
        "title": {"type": "string", "description": "事由关键词，如「火锅」；不填返回最近一笔"},
    }},
)
def aa_status(ctx: ToolContext, title: str | None = None) -> ToolResult:
    q = select(AABill).where(AABill.user_id == ctx.user_id).order_by(AABill.created_at.desc())
    bills = list(ctx.db.scalars(q))
    bill = next((b for b in bills if title and title in b.title), bills[0] if bills else None)
    if bill is None:
        return ToolResult({"status": "none", "summary": "你还没有发起过 AA 收款。"}, notice_card("你还没有发起过 AA 收款。"))
    card = aa_card(ctx.db, bill)
    others = [s for s in card["shares"] if s["status"] != "self"]
    paid = sum(1 for s in others if s["status"] == "paid")
    summary = f"{f'「{bill.title}」' if bill.title else ''}AA 收款：{paid}/{len(others)} 人已付清。"
    data = {"title": bill.title, "total_yuan": card["total"], "status_label": card["status_label"],
            "received_yuan": card["received"], "expected_yuan": card["expected"], "summary": summary,
            "shares": [{"name": s["name"], "amount_yuan": s["amount"], "status": s["status_label"]} for s in card["shares"]]}
    return ToolResult(data, card)


def aa_mark_paid(db: Session, *, user_id: int, share_id: int) -> dict:
    """模拟参与人付款（演示用）：对方银行入账一笔，份额改为已付清；其他人都付清时整单改为已付清。"""
    share = ownership.owned(db, AAShare, share_id, user_id)
    if share is None or share.is_initiator:
        ownership.record_denied(db, user_id, AAShare, share_id)
        db.commit()
        raise LookupError("收款记录不存在")
    bill = db.get(AABill, share.bill_id)
    if share.status == "sent":
        post(db, account=_debit_account(db, user_id), direction="in", amount_fen=share.amount_fen,
             counterparty=share.name, contra_code="CLEARING:INTERBANK", category="AA收款", memo=f"{bill.title} AA",
             channel="system")
        share.status, share.paid_at = "paid", now()
        if all(s.status != "sent" for s in _shares(db, bill)):
            bill.status = "paid"
        audit.record(db, "aa", "aa_share_paid", {"bill_id": bill.id, "share_id": share.id, "amount_fen": share.amount_fen})
    return aa_card(db, bill)
