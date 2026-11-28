"""理财（WS5）：风险测评 F-WM-01、推荐 02、对比 03、持仓与收益 04（🟢），申购 06 🔴、赎回 07 🔴。

- 适当性：产品风险等级 R 高于客户风险承受能力 C、没做测评或测评过期，一律拦截。拦截写在策略上下文的 block_reason 里，
  提议时和执行前重新校验用同一个构造器，写工具执行时再查一遍；不靠提示词。
- 测评：问卷卡由用户逐题点选，答案只能通过选择卡回传（loop 的 _selection_turn），模型没有提交答案的工具；
  算分由系统完成，结果经用户确认后生效。可购范围扩大（等级比上次高）时上浮 🔴。
- 赎回：主动部分或全部赎回逐笔人脸和短信验证；费用、亏损、大额继续提示（rules.yaml 的 wealth_redeem_*）。
- 数字全部由后端计算，卡片按模板渲染；话术不承诺本金或收益，卡片在出口处再过一遍合规检查（agent/grounding.promise_words）。
"""

import math
import re
import secrets
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..agent.grounding import promise_words
from ..auth.actions import ACTIVE, PolicyEnv, base_context, propose_action
from ..cards import auth_reply, clarify_card, notice_card
from ..cards import action_display as _action_display
from ..clock import now
from ..core_mock import wealth as wm
from ..core_mock.ledger import LedgerError, post
from ..models import Account, ChatSession, PendingAction, RiskProfile, Transaction, WealthHolding, WealthProduct
from ..security import ownership
from ..money import fmt_yuan, parse_amount
from ..nlu import (amounts_in, card_amount_text, ordinal_mentions, rule_intent, strip_ordinal,
                   strip_wealth_demonstratives, wealth_demonstrative_mentions)
from ..nlu.when import parse_date
from ..policy import PolicyContext, Risk, load_rules
from . import ToolContext, ToolResult, bank_tool

SOURCE = "理财系统（模拟）"
DISCLAIMER = "产品均为虚构，数据为模拟。理财非存款，产品有风险，投资须谨慎；业绩比较基准和历史收益不代表未来表现。"
HIDDEN = "（该内容未通过话术合规检查，已隐藏）"
RISK_LABEL, LEVEL_LABEL = wm.RISK_LABEL, wm.LEVEL_LABEL

_PRODUCT_PARAM = {"type": "string", "description": "用户说了产品名、序号或「这两个」时照抄原话，如「活钱宝」「第一个」；对比时写上所有产品。"
                                                   "用户按收益、风险、期限等描述指代（如「收益最高的那个」「封闭期最短的两款」）时，"
                                                   "按对话里展示过的产品填产品全名，不要照抄描述，系统会请用户确认"}
_AMOUNT_PARAM = {"type": "string", "description": "金额照抄用户原话，如「1万」「五千」，不要换算；用户没说就不填"}
_DURATION = re.compile(r"([一二两三四五六七八九十半\d]+\s*个?(?:年|月|天|周|星期))")


# ---------- 合规出口 ----------

def scrub(obj):
    """卡片出口的合规检查：含「保本」「稳赚」这类承诺说法的字符串整段换成提示。模板本身不会出现，这是兜底。"""
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return HIDDEN if isinstance(obj, str) and promise_words(obj) else obj


def action_display(**kw) -> dict:
    return scrub(_action_display(**kw))


# ---------- 查找 ----------

def all_products(db: Session) -> list[WealthProduct]:
    return list(db.scalars(select(WealthProduct).order_by(func.length(WealthProduct.code), WealthProduct.code)))


_CODE = re.compile(r"WM\d+", re.IGNORECASE)


def _named_mentions(db: Session, text: str | None) -> list[tuple[int, WealthProduct]]:
    if not text:
        return []
    # WM010 不能同时命中 WM01。代码整段读取，中文产品名和别名仍可嵌在原话中。
    positions = {}
    for match in _CODE.finditer(text):
        positions.setdefault(match[0].upper(), match.start())
    hits = []
    for code, name, aliases in db.execute(select(WealthProduct.code, WealthProduct.name, WealthProduct.aliases)):
        indices = [i for n in (name.removesuffix("（虚构）"), *aliases) if (i := text.find(n)) >= 0]
        if code in positions:
            indices.append(positions[code])
        if indices:
            hits.append((min(indices), code))
    if not hits:
        return []
    products = {p.code: p for p in db.scalars(select(WealthProduct).where(WealthProduct.code.in_([c for _, c in hits])))}
    return [(pos, products[code]) for pos, code in sorted(hits)]


def find_products(db: Session, text: str | None) -> list[WealthProduct]:
    """按在话里出现的先后顺序，找出提到的产品（名称、别名、代码）。"""
    return [p for _, p in _named_mentions(db, text)]


def _clean(db: Session, text: str) -> str:
    """找金额前先去掉产品名（「安享90天」里的 90）并隔开期限（「5万一年内」不能读成 51000）。"""
    found = [p for _, p in _named_mentions(db, text)]
    codes = {p.code for p in found}
    text = _CODE.sub(lambda m: " " if m[0].upper() in codes else m[0], text)
    names = {n for p in found for n in (p.name, p.name.removesuffix("（虚构）"), *p.aliases)}
    for name in sorted(names, key=len, reverse=True):
        text = text.replace(name, " ")
    return _DURATION.sub(r" \1", strip_ordinal(text))


def amount_text_in(db: Session, text: str) -> str | None:
    return card_amount_text(_clean(db, text))


_SUBSCRIBE_VERB = re.compile(r"申购|认购|购买|买入?|投资(?!者)|投(?!资|诉)")
_CLAUSE_BREAK = re.compile(r"[，,。；;!?！？\n]")
_ALTERNATIVE = re.compile(r"或|还是|改成|改为|换成")


def _subscription_amount_in(db: Session, text: str) -> str | None:
    """只取申购动词所带的金额、紧邻的金额补语，或追问/卡片上的单独金额。"""
    clean = strip_wealth_demonstratives(_clean(db, text))
    # 保留千分位的数值，避免把两个金额分句拼成一个数字。
    clean = re.sub(r"(?<![\d,])\d{1,3}(?:,\d{3})+(?!\d)", lambda m: m[0].replace(",", ""), clean)
    clauses = _CLAUSE_BREAK.split(clean)
    purchases = [(i, verb) for i, clause in enumerate(clauses) for verb in _SUBSCRIBE_VERB.finditer(clause)]
    if not purchases:
        candidates = [part.strip() for part in clauses if part.strip()]
    else:
        if len(purchases) != 1:
            return None
        i, verb = purchases[0]
        before, after = clauses[i][:verb.start()].strip(), clauses[i][verb.end():].strip()
        # 「用5000元买活钱宝」和「买活钱宝，5000元」都明确指定了金额。
        before = re.split(r"用|拿出?|花|把", before)[-1].removesuffix("来").removesuffix("去").strip()
        candidates = [before] if parse_amount(before) is not None else []
        after = after.removesuffix("的").strip()
        # 「买收益最高的那个，1万」：动词后是对产品的描述、不是金额，金额在后一个分句里
        if after and (parse_amount(after) is not None or len(clauses) == i + 1):
            candidates.append(after)
        for clause in clauses[i + 1:]:
            value = clause.strip()
            if not value:
                continue
            if _ALTERNATIVE.match(value):
                return None
            if parse_amount(value) is None:
                break
            candidates.append(value)

    if len(candidates) != 1:
        return None
    candidate = candidates[0]
    # 产品名可能原本隔开了两个数，去掉名字后也不能把它们合成新金额。
    return candidate if parse_amount(candidate) in amounts_in(candidate) else None


def _amount_from_user(db: Session, fen: int, texts: list[str]) -> bool:
    """金额必须能在用户最近说的话里找到（去掉产品名、期限之后），不能是模型自己编的。"""
    return any(fen in amounts_in(_clean(db, t)) for t in texts)


def horizon_days(text: str | None) -> int | None:
    """「一年内不用」→ 365，「半年」→ 180，「3个月」→ 90，「随时要用」→ 1。说不出期限就是 None。"""
    t = text or ""
    if re.search(r"随时|随用随取|活期|马上要用", t):
        return 1
    if "半年" in t:
        return 180
    for pat, unit in ((r"([一二两三四五六七八九十\d]+)\s*年", 365), (r"([一二两三四五六七八九十\d]+)\s*个?月", 30),
                      (r"([一二两三四五六七八九十\d]+)\s*(?:周|个?星期)", 7), (r"([一二两三四五六七八九十百\d]+)\s*天", 1)):
        if (m := re.search(pat, t)) and (n := parse_amount(m.group(1))):
            return n // 100 * unit
    return None


def latest_profile(db: Session, user_id: int) -> RiskProfile | None:
    return db.scalars(select(RiskProfile).where(RiskProfile.user_id == user_id).order_by(RiskProfile.id.desc())).first()


def _valid(profile: RiskProfile | None) -> bool:
    return profile is not None and profile.level in LEVEL_LABEL and profile.expires_at > now()


def _profile_view(profile: RiskProfile | None) -> dict | None:
    if profile is None or profile.level not in LEVEL_LABEL:
        return None
    return {"level": LEVEL_LABEL[profile.level], "level_n": profile.level, "level_num": profile.level, "score": profile.score,
            "assessed_on": f"{profile.assessed_at:%Y-%m-%d}", "expires_on": f"{profile.expires_at:%Y-%m-%d}",
            "valid": _valid(profile), "range": _range(profile.level)}


def _range(level: int) -> str:
    return "R1" if level == 1 else f"R1–R{level}"


def suitability_problem(p: WealthProduct, profile: RiskProfile | None) -> str | None:
    """适当性硬过滤：没测评、测评过期、产品风险等级高于客户承受能力，都不能申购。"""
    if profile is None or profile.level not in LEVEL_LABEL:
        return "你还没有做风险测评，申购理财前需要先完成测评"
    if not _valid(profile):
        return f"你的风险测评已于 {profile.expires_at:%Y-%m-%d} 过期，申购理财前需要重新测评"
    if p.risk_level > profile.level:
        return (f"{p.name}的风险等级为 {RISK_LABEL[p.risk_level]}，高于你的风险承受能力 {LEVEL_LABEL[profile.level]}，"
                f"按适当性要求不能申购")
    return None


def _debit(db: Session, user_id: int) -> Account:
    return db.scalars(select(Account).where(Account.user_id == user_id, Account.kind == "debit")).one()


def _spendable(db: Session, acct: Account, exclude: PendingAction | None = None) -> int:
    """账面余额尚未扣除待确认的预占。只减本借记账户当前有效的预占，心愿罐单独出资。"""
    active = db.scalars(select(PendingAction).where(
        PendingAction.user_id == acct.user_id, PendingAction.status.in_(ACTIVE),
        PendingAction.expires_at >= now(), PendingAction.reserved_fen > 0))
    reserved = sum(a.reserved_fen for a in active if (exclude is None or a.id != exclude.id)
                   and not a.args.get("pot_id")
                   and a.args.get("from_account_id", a.args.get("account_id")) == acct.id)
    return max(0, acct.balance_fen - reserved)


# ---------- 产品指标（全部由净值公式算出） ----------

def _today() -> date:
    return now().date()


def nav(p: WealthProduct, day: date | None = None) -> Decimal:
    return wm.nav_at(p.nav_model, p.inception_on, day or _today())


def _return_bp(p: WealthProduct, days: int) -> float:
    return float(nav(p) / nav(p, _today() - timedelta(days=days)) - 1) * 10_000


def _drawdown_bp(p: WealthProduct, days: int = 365) -> float:
    peak, worst = Decimal(0), 0.0
    for d in range(days, -1, -1):
        v = nav(p, _today() - timedelta(days=d))
        peak = max(peak, v)
        worst = max(worst, float(1 - v / peak) * 10_000)
    return worst


def yield_ref(p: WealthProduct) -> tuple[str, str, float]:
    """收益参考：(标签, 文字, 用于排序的基点数)。封闭式看业绩比较基准，现金管理类看 7 日年化，净值型看近一年。"""
    if p.benchmark_low_bp is not None:
        return ("业绩比较基准", f"{wm.pct(p.benchmark_low_bp)}–{wm.pct(p.benchmark_high_bp)}",
                (p.benchmark_low_bp + p.benchmark_high_bp) / 2)
    if p.risk_level == 1:
        bp = _return_bp(p, 7) * 365 / 7
        return "7日年化（示例）", wm.pct(round(bp)), bp
    bp = _return_bp(p, 365)
    return "近一年收益率（示例）", wm.pct(round(bp)), bp


def _term_label(p: WealthProduct) -> str:
    return "开放式，随时可赎回" if not p.term_days else f"封闭 {p.term_days} 天"


def _liquidity_label(p: WealthProduct) -> str:
    if p.term_days:
        return f"封闭期内不能赎回，到期后 T+{p.settle_days} 到账"
    return "随时赎回，实时到账" if p.settle_days == 0 else f"随时赎回，T+{p.settle_days} 到账"


def _fee_label(p: WealthProduct) -> str:
    sub = f"申购费 {wm.pct(p.sub_fee_bp)}" if p.sub_fee_bp else "免申购费"
    red = (f"持有不足 {p.redeem_fee_days} 天赎回收 {wm.pct(p.redeem_fee_bp)}" if p.redeem_fee_bp else "无赎回费")
    return f"{sub}；{red}"


def _risk_note(p: WealthProduct) -> str:
    if p.risk_level >= 4:
        return "净值波动大，可能出现较大亏损"
    if p.risk_level == 3:
        return "净值会有波动，可能出现亏损"
    return "收益不确定，业绩比较基准和示例收益不代表未来表现"


def _disclosure(p: WealthProduct) -> str:
    return (f"风险揭示：理财非存款，产品有风险，投资须谨慎。本产品为{p.kind}产品，风险等级 {RISK_LABEL[p.risk_level]}，"
            f"{_risk_note(p)}；不承诺本金和收益，{'封闭期内不能赎回' if p.term_days else '赎回按赎回当日净值计算'}。"
            f"产品为虚构，仅供演示。")


def _product_view(p: WealthProduct) -> dict:
    label, text, _ = yield_ref(p)
    return {"code": p.code, "name": p.name, "kind": p.kind, "risk": RISK_LABEL[p.risk_level], "risk_n": p.risk_level,
            "term": _term_label(p), "liquidity": _liquidity_label(p), "yield_label": label, "yield": text,
            "min_purchase": fmt_yuan(p.min_purchase_fen), "fee": _fee_label(p), "risk_note": _risk_note(p)}


def _meta() -> dict:
    return {"as_of": now().strftime("%Y-%m-%d %H:%M"), "source": SOURCE, "disclaimer": DISCLAIMER}


def fit_of(p: WealthProduct, profile: RiskProfile | None) -> dict:
    if not _valid(profile):
        return {"ok": None, "text": "完成风险测评后可知"}
    if p.risk_level > profile.level:
        return {"ok": False, "text": "超出你的风险承受能力，不能购买"}
    return {"ok": True, "text": "在你的承受范围内"}


def _set_question(ctx: ToolContext, question: dict | None) -> None:
    state = dict(ctx.session.state or {})
    if question:
        state["pending_question"] = question
    elif (state.get("pending_question") or {}).get("kind") == "wealth":
        state.pop("pending_question", None)
    ctx.session.state = state  # 整体赋值，JSON 列才会被识别为已修改


# ---------- F-WM-01 风险测评 ----------

def _quiz(ctx: ToolContext, reason: str | None = None) -> ToolResult:
    """展示问卷卡。qid 记在会话里，回传答案时必须对上，答案只能来自用户在卡片上的点选。"""
    qid = secrets.token_hex(6)
    ctx.session.state = {**(ctx.session.state or {}), "risk_quiz": qid}
    profile = _profile_view(latest_profile(ctx.db, ctx.user_id))
    if reason:
        reply = reason + "。请在问卷卡上逐题选择。"
    elif profile and profile["valid"]:
        reply = f"你当前的风险承受能力是 {profile['level']}，有效期至 {profile['expires_on']}。重新测评请在问卷卡上逐题选择。"
    else:
        reply = "请在问卷卡上逐题选择，提交后系统按规则计算你的风险承受能力。"
    card = scrub({
        "type": "wealth_quiz", "qid": qid, "version": wm.QUIZ_VERSION, "questions": wm.quiz_view(), "profile": profile,
        "reason": reason, "reply": reply,
        "note": "请本人逐题选择，系统和 AI 都不会替你作答，也不会根据聊天内容推断答案。提交后按规则算出 C1–C5，"
                "由你确认后生效，有效期 12 个月。", **_meta()})
    return ToolResult({"status": "quiz_shown", "profile": profile, "reason": reason,
                       "note": "问卷卡已展示。答案只能由用户在卡片上逐题点选，你不能代填、不能根据聊天内容推断答案，"
                               "也不要把题目列出来让用户在对话里回答。"}, card)


@bank_tool(
    name="wealth.assessment", domain="wealth", base_risk=Risk.GREEN,
    description="风险测评：展示风险测评问卷卡（5 道题），并返回用户当前的风险承受能力（C1–C5）和有效期。"
                "用户要做测评、问自己的风险等级时调用。答案只能由用户在卡片上逐题点选，你不能代填，也不能根据聊天内容推断。",
    capability="理财风险测评", examples=("我想做个风险测评",),
)
def assessment(ctx: ToolContext) -> ToolResult:
    return _quiz(ctx)


def _pop_resume(session: ChatSession) -> dict | None:
    state = dict(session.state or {})
    resume = state.pop("wealth_resume", None)
    if resume is not None:
        session.state = state
    return resume


def submit_quiz(ctx: ToolContext, selection: dict) -> ToolResult:
    """问卷卡回传的答案（用户在卡片上逐题点选）→ 系统算分 → 生成确认卡，确认后才保存。"""
    state = ctx.session.state or {}
    qid = selection.get("qid")
    if not qid or qid != state.get("risk_quiz"):
        _pop_resume(ctx.session)
        return ToolResult({"status": "quiz_expired"}, notice_card("这份问卷已经失效，请重新发起风险测评。", "warning"))
    resume = state.get("wealth_resume")
    if resume and resume.get("qid") != qid:
        _pop_resume(ctx.session)
        resume = None
    answers = selection.get("answers")
    try:
        score, level, capped = wm.score_answers(answers)
    except wm.QuizError as e:
        return ToolResult({"status": "quiz_invalid", "message": str(e)}, notice_card(f"{e}。", "warning"))
    # 一份问卷只能提交一次，只有成功生成的测评确认卡才能继续持有待接回申购。
    ctx.session.state = {k: v for k, v in state.items() if k not in ("risk_quiz", "wealth_resume")}
    prev = latest_profile(ctx.db, ctx.user_id)
    expires = now() + timedelta(days=wm.PROFILE_VALID_DAYS)
    rows = [["测评得分", f"{score} 分（满分 100）"], ["风险承受能力", LEVEL_LABEL[level]],
            ["可购买产品", f"风险等级 {_range(level)}"], ["有效期至", f"{expires:%Y-%m-%d}"]]
    if capped:
        by_score = min(5, max(1, math.ceil(score / 20)))
        rows.append(["说明", f"按得分为 {LEVEL_LABEL[by_score]}；「最大可承受亏损」一题是保守约束，按 {LEVEL_LABEL[level]} 确定"])
    if prev and prev.level in LEVEL_LABEL:
        rows.append(["上次测评", f"{LEVEL_LABEL[prev.level]}（{prev.assessed_at:%Y-%m-%d}，{'有效' if _valid(prev) else '已过期'}）"])
    display = action_display(title="风险测评结果确认", verb="保存测评结果", summary=f"保存风险测评结果：{LEVEL_LABEL[level]}",
                             rows=rows, fields={"op": "assess", "level": level, "score": score})
    args = {"answers": {k: answers[k] for k in sorted(answers)}, "version": wm.QUIZ_VERSION, "score": score, "level": level}
    result = propose_action(ctx, tool="wealth.assess_save", args=args, display=display,
                            data={"score": score, "level": LEVEL_LABEL[level]})
    if resume and result.card and result.card["type"] == "confirm":
        ctx.session.state = {**ctx.session.state, "wealth_resume": {**resume, "action_id": result.card["action_id"]}}
    return result


def drop_resume(db: Session, action: PendingAction) -> None:
    """测评动作终止时，清理与之关联的待接回申购。"""
    if action.tool != "wealth.assess_save" or not action.session_id:
        return
    session = db.get(ChatSession, action.session_id)
    if session and (resume := (session.state or {}).get("wealth_resume")):
        if resume.get("action_id") == action.id:
            _pop_resume(session)


def resume_after_assess(db: Session, action: PendingAction) -> list[dict]:
    if action.tool != "wealth.assess_save" or action.status != "succeeded" or not action.session_id:
        return []
    session = db.get(ChatSession, action.session_id)
    resume = (session.state or {}).get("wealth_resume") if session else None
    if not resume or resume.get("action_id") != action.id:
        return []
    _pop_resume(session)
    if not _within_wealth_timeout(resume):
        return []
    product = db.get(WealthProduct, resume["code"])
    if product is None:
        return []
    ctx = ToolContext(db=db, user_id=action.user_id, session=session, trace_id=action.trace_id,
                      user_texts=[resume["user_text"]], channel="app")
    # 旧会话可能暂存了工资等其他金额，按原申购分句重新核对。
    amount_text = _subscription_amount_in(db, resume["user_text"])
    result = subscribe_flow(ctx, product.name, amount_text, pick_confirmed=True)
    audit.record(db, action.trace_id, "wealth_subscribe_resumed",
                 {"action_id": action.id, "product": product.code, "status": result.data.get("status")}, action.session_id)
    if result.card:
        return [result.card]
    return [notice_card(result.data["ask"])] if result.data.get("ask") else []


def _assess_context(db: Session, args: dict, env: PolicyEnv) -> PolicyContext:
    try:
        score, level, _ = wm.score_answers(args["answers"])
        same = (score, level, args["version"]) == (args["score"], args["level"], wm.QUIZ_VERSION)
        problem = None if same else "测评结果与答案不一致"
    except wm.QuizError as e:
        level, problem = 0, str(e)
    prev = latest_profile(db, env.user_id)
    raises = prev is not None and prev.level in LEVEL_LABEL and level > prev.level
    return base_context(db, env, tool="wealth.assess_save", block_reason=problem,
                        facts={"op": "assess", "raises": raises})


@bank_tool(
    name="wealth.assess_save", domain="wealth", base_risk=Risk.YELLOW, side_effect=True, llm_visible=False,
    policy_context=_assess_context, description="保存风险测评结果。只能由工具网关凭执行令牌调用。",
)
def assess_save(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    profile = ownership.replay(db, RiskProfile, idempotency_key, user_id)
    if profile is None:  # 幂等：同一个动作只保存一次
        score, level, _ = wm.score_answers(args["answers"])  # 不信参数里的分数，重新算
        if (score, level) != (args["score"], args["level"]):
            raise LedgerError("测评结果与答案不一致")
        at = now()
        profile = RiskProfile(user_id=user_id, level=level, score=score, answers=args["answers"], version=args["version"],
                              assessed_at=at, expires_at=at + timedelta(days=wm.PROFILE_VALID_DAYS),
                              idempotency_key=idempotency_key)
        db.add(profile)
        db.flush()
    return {"status": "succeeded", "level": LEVEL_LABEL[profile.level],
            "receipt_rows": [["生效时间", f"{profile.assessed_at:%Y-%m-%d %H:%M:%S}"]]}


# ---------- F-WM-02 推荐 ----------

_NEGATED_STEADY = re.compile(r"(?:不要|别|不想|不用)(?:太过?|那么|这么|过于|特别|很)?(?:保守|偏稳|稳妥|稳一点|稳|低风险)")
_STEADY_PREFERENCE = re.compile(r"稳一点|稳妥|保守|不想亏|不能亏|怕亏|低风险|风险低一点|偏稳")
_STEADY_RISK_LIMIT = 2
_RECOMMEND_PURPOSE = re.compile(r"应急|买房|学费|养老|旅游")


def _scores(cands: list[WealthProduct], level: int, horizon: int | None) -> dict[str, float]:
    """技术文档 §7.5：0.25 收益匹配 + 0.25 风险偏好匹配 + 0.20 流动性 + 0.20 期限 + 0.10 费率；
    1 个月内要用钱时流动性权重调到 0.35、收益降到 0.10。"""
    w_yield, w_risk, w_liq, w_term, w_fee = (0.10, 0.25, 0.35, 0.20, 0.10) if horizon is not None and horizon <= 30 else (
        0.25, 0.25, 0.20, 0.20, 0.10)
    yields = {p.code: yield_ref(p)[2] for p in cands}
    top = max(yields.values(), default=0) or 1
    out = {}
    for p in cands:
        y = max(yields[p.code], 0) / top if top > 0 else 0
        r = 1 - (level - p.risk_level) / 4
        if p.term_days:
            liq = max(0.0, 0.5 - p.term_days / 800)
        else:
            liq = {0: 1.0, 1: 0.8}.get(p.settle_days, 0.7)
        term = (p.term_days / horizon if p.term_days else 0.6) if horizon else 0.5
        fee = 1 - min(1, (p.sub_fee_bp + p.redeem_fee_bp) / 200)
        out[p.code] = round(100 * (w_yield * y + w_risk * r + w_liq * liq + w_term * term + w_fee * fee))
    return out


def _why(p: WealthProduct, level: int, horizon: int | None, purpose: str) -> list[str]:
    label, text, _ = yield_ref(p)
    why = [f"风险等级 {RISK_LABEL[p.risk_level]}，在你的 {LEVEL_LABEL[level]} 承受范围内", f"{label} {text}"]
    if p.term_days and horizon:
        why.append(f"封闭 {p.term_days} 天，不超过你的资金使用期限")
    else:
        why.append(_liquidity_label(p))
    if purpose:
        why.append(f"你提到这笔钱用于{purpose}")
    return why


def _diff(a: WealthProduct, b: WealthProduct) -> str:
    """前两名的差别：只陈述事实，不下「哪个更好」的结论。"""
    parts = []
    if a.risk_level != b.risk_level:
        lo, hi = (a, b) if a.risk_level < b.risk_level else (b, a)
        parts.append(f"{lo.name}风险等级更低（{RISK_LABEL[lo.risk_level]}），{hi.name}为 {RISK_LABEL[hi.risk_level]}")
    if (a.term_days, a.settle_days) != (b.term_days, b.settle_days):
        parts.append(f"流动性上，{a.name}{_liquidity_label(a)}，{b.name}{_liquidity_label(b)}")
    ya, yb = yield_ref(a), yield_ref(b)
    parts.append(f"收益参考上，{a.name}{ya[0]} {ya[1]}，{b.name}{yb[0]} {yb[1]}")
    return "；".join(parts) + "。"


_BUDGET_NUMBER = r"([\d一二两三四五六七八九十百千万零点.,]+)"
_KEEP = re.compile(r"(?:保留|预留|须留|需留|留足|留出|留)\s*" + _BUDGET_NUMBER)
_INVEST = re.compile(r"(?:拟投(?:入)?|打算投(?:入)?|计划投(?:入)?|投入|预算)\s*" + _BUDGET_NUMBER)
_DATE_TEXT = re.compile(r"(?<!\d)(\d{4}[-/]\d{1,2}[-/]\d{1,2})(?!\d)")
_BUDGET_INVEST_SHARE = {1: 20, 2: 30, 3: 40, 4: 50, 5: 60}
# 当前问卷 q3 的选项顺序：随时、半年以内、半年到 1 年、1 到 3 年、3 年以上。
_BUDGET_HORIZON_DAYS = {"a": 30, "b": 180, "c": 365, "d": 730, "e": 1095}


def _budget_amount(raw: str, allow_zero=False) -> int | None:
    if allow_zero and re.fullmatch(r"(?:0+(?:\.0{1,2})?|零)(?:元|块)?", raw.strip()):
        return 0
    return parse_amount(raw)


def _use_date(text: str) -> str | None:
    if exact := _DATE_TEXT.search(text):
        try:
            y, m, d = map(int, re.split(r"[-/]", exact[1]))
            return date(y, m, d).isoformat()
        except ValueError:
            return ""
    if day := parse_date(text, now()):
        return day.isoformat()
    days = horizon_days(text)
    if days is None:
        return None
    try:
        return (_today() + timedelta(days=days)).isoformat()
    except (OverflowError, ValueError):
        return ""


def accepts_recommendation(ctx: ToolContext, text: str) -> bool:
    if not (ctx.session.state or {}).get("wealth_picks"):
        return False
    return bool(re.fullmatch(r"(?:好的?[，, ]*)?(?:采纳(?:你的|这个|这份)?(?:推荐|建议)|(?:就)?选第[一二三123][个款])"
                             r"[了吧。！! ]*", text.strip()))


_BUDGET_CLAUSE = re.compile(r"[，。；;！!？?]|,(?!\d)")
_USE_MONEY = re.compile(r"要用.{0,4}?[钱款]|[钱款].{0,6}?要用|用钱|用款")
_WEALTH_WORDS = re.compile(r"理财|投资|拟投|投入|保留|须留|用款")


def budget_followup(ctx: ToolContext, text: str, other_business: Callable[[str], bool] | None = None) -> bool:
    """仅接本会话的理财推荐追问，或本轮明确改用款日、拟投额、保留额的话。

    other_business 由编排层传入（心愿罐、购物、跨场景动作），命中就交回原分流，旧预算不动。"""
    state = ctx.session.state or {}
    if "wealth_budget" not in state:
        return False
    pending = state.get("pending_question") or {}
    answering = pending.get("kind") == "wealth" and pending.get("op") == "recommend"
    if pending and not answering:
        return False
    if other_business is not None and other_business(text):
        return False
    for clause in _BUDGET_CLAUSE.split(text):
        if (keep := _KEEP.search(clause)) and _budget_amount(keep[1], True) is not None:
            return True
        if (invest := _INVEST.search(clause)) and _budget_amount(invest[1]) is not None and (
                answering or not invest.group().startswith("预算") or _WEALTH_WORDS.search(text)):
            return True
        if _use_date(clause) is not None and ("用款日" in clause or _USE_MONEY.search(clause)):
            return True
    if answering:  # 追问时的整句短答：裸金额，或在缺用款日时答日期
        return (_budget_amount(text, True) is not None
                or not (state.get("wealth_budget") or {}).get("need_on") and _use_date(text) is not None)
    return False


def _chat_budget(ctx: ToolContext, text: str) -> dict:
    budget = dict((ctx.session.state or {}).get("wealth_budget") or {})
    if (raw := _budget_amount(text, True)) is not None:
        if not budget.get("amount_fen"):
            budget["amount_fen"] = raw
        elif budget.get("retain_fen") is None:
            budget["retain_fen"] = raw
        return budget
    amounts_text = _DURATION.sub(" ", _DATE_TEXT.sub(" ", text))
    keep, invest = _KEEP.search(amounts_text), _INVEST.search(amounts_text)
    if invest is None and not re.search(r"可支配|可用余额|账面余额", amounts_text):
        invest = re.search(r"我有\s*" + _BUDGET_NUMBER, amounts_text)
    if keep:
        budget["retain_fen"] = _budget_amount(keep[1], True)
    if invest:
        budget["amount_fen"] = _budget_amount(invest[1])
    else:
        # 去除保留额、日期及期限后，才读“5000块闲钱”一类未加标签的拟投额。
        rest = _DURATION.sub(" ", _DATE_TEXT.sub(" ", _KEEP.sub(" ", text)))
        if not re.search(r"可支配|可用余额|账面余额", rest) and re.search(r"[元块万千百]", rest) and (amount := amount_text_in(ctx.db, rest)):
            budget["amount_fen"] = _budget_amount(amount)
    due = _use_date(text)
    if due is not None:
        budget["need_on"] = due
    return budget


@bank_tool(
    name="wealth.recommend", domain="wealth", base_risk=Risk.GREEN,
    description="按本人测评、拟投额、必须保留额和最早用款日筛选在售模拟理财产品；缺少输入时返回预算卡。"
                "改用款日或预算只重新筛选。没测评或过期时先补测。",
    capability="理财产品推荐", examples=("有什么适合我的理财",),
    parameters={"type": "object", "properties": {
        "horizon_text": {"type": "string", "description": "照抄用户说的用款日或期限"},
        "amount_text": _AMOUNT_PARAM,
    }},
)
def recommend(ctx: ToolContext, horizon_text: str | None = None, amount_text: str | None = None) -> ToolResult:
    # 保留模型工具的既有参数，预算只采用用户原话和本人在页面填写的值。
    text = ctx.user_texts[0] if ctx.user_texts else ""
    _remember_preference(ctx, text)
    return _recommend(ctx, _chat_budget(ctx, text))


def _remember_preference(ctx: ToolContext, text: str) -> None:
    """REQ-0004：记下「稳一点」和用途。预算卡要再填一轮，偏好存在会话里，填卡后筛选仍生效。
    新的推荐请求重新判断；补预算的追问（意图 unknown）沿用上一轮的偏好。"""
    state = dict(ctx.session.state or {})
    intent = rule_intent(text)
    pref = {} if intent.intent == "wealth" and intent.slots.get("op") == "recommend" else dict(state.get("wealth_pref") or {})
    if _STEADY_PREFERENCE.search(_NEGATED_STEADY.sub("", text)):
        pref["steady"] = True
    elif _NEGATED_STEADY.search(text):
        pref["steady"] = False
    if purpose := _RECOMMEND_PURPOSE.search(text):
        pref["purpose"] = purpose.group()
    ctx.session.state = {**state, "wealth_pref": pref}


def budget_from_card(ctx: ToolContext, selection: dict) -> ToolResult:
    budget = {"amount_fen": _budget_amount(str(selection.get("amount") or "")[:32]),
              "retain_fen": _budget_amount(str(selection.get("retain", ""))[:32], True),
              "need_on": str(selection.get("need_on") or "")[:16]}
    return _recommend(ctx, budget)


def _suggest_budget(db: Session, profile: RiskProfile, budget: dict, available: int, risk_limit: int, today: date) -> dict | None:
    """只估算预算卡的空白项，建议值由用户提交后才进入预算。"""
    suggestion, reasons = {}, []
    retain = budget.get("retain_fen")
    if retain is None:
        step = 10_000  # 100 元，以整数分四舍五入
        retain = (available * 30 + step * 50) // (step * 100) * step
        suggestion["retain_fen"] = retain
        reasons.append("预留约 30% 作备用金并取整到百元")
    if budget.get("amount_fen") is None:
        minimum = db.scalar(select(WealthProduct.min_purchase_fen).where(
            WealthProduct.status == "on_sale", WealthProduct.risk_level <= risk_limit,
        ).order_by(WealthProduct.min_purchase_fen).limit(1))
        remaining = available - retain
        if minimum is None or remaining < minimum:
            return None
        share = _BUDGET_INVEST_SHARE[profile.level]
        step = 100_000  # 1,000 元
        rounded = remaining * share // (100 * step) * step
        suggestion["amount_fen"] = max(rounded, minimum)
        if rounded < minimum:
            reasons.append("拟投额按在售适当产品的最低起购额估算")
        else:
            reasons.append(f"拟投额按扣除保留额后余额的 {share}% 向下取整到千元")
    source = f"按你的测评（{LEVEL_LABEL[profile.level]}）"
    if reasons:
        source += f"和可支配余额 {fmt_yuan(available)} 元"
    if "need_on" not in budget:
        answers = profile.answers
        answer = answers.get("q3") if profile.version == wm.QUIZ_VERSION and isinstance(answers, dict) else None
        days = _BUDGET_HORIZON_DAYS.get(answer) if isinstance(answer, str) else None
        reasons.append(f"按问卷的资金期限将最早用款日估为 {days} 天后" if days else "最早用款日暂按 365 天后估算")
        suggestion["need_on"] = (today + timedelta(days=days or 365)).isoformat()
    if not suggestion:
        return None
    return {**suggestion, "basis": f"{source}估算，{'，'.join(reasons)}，可按实际需要修改。"}


def _recommend(ctx: ToolContext, budget: dict) -> ToolResult:
    db = ctx.db
    profile = latest_profile(db, ctx.user_id)
    if not _valid(profile):
        reason = (f"你的风险测评已于 {profile.expires_at:%Y-%m-%d} 过期，推荐理财前需要重新测评"
                  if profile and profile.level in LEVEL_LABEL
                  else "推荐理财前需要先完成风险测评")
        return _quiz(ctx, reason)
    pref = (ctx.session.state or {}).get("wealth_pref") or {}
    prefers_steady, purpose = bool(pref.get("steady")), pref.get("purpose", "")  # REQ-0004：偏好只往下收风险上限
    risk_limit = min(profile.level, _STEADY_RISK_LIMIT) if prefers_steady else profile.level
    amount, retain = budget.get("amount_fen"), budget.get("retain_fen")
    today = _today()
    try:
        due = date.fromisoformat(budget.get("need_on") or "")
        horizon = (due - today).days
        if horizon < 0:
            raise ValueError
    except ValueError:
        due, horizon = None, None
        budget.pop("need_on", None)
    available = _spendable(db, _debit(db, ctx.user_id))
    ctx.session.state = {**(ctx.session.state or {}), "wealth_budget": budget, "wealth_picks": []}
    common = {"type": "wealth_recommend", "profile": _profile_view(profile), "budget": budget,
              "available_fen": available, "today": today.isoformat(), **_meta()}
    if not amount or retain is None or due is None:
        _set_question(ctx, {"kind": "wealth", "op": "recommend"})
        ask = "请填写本笔拟投金额、必须保留金额（可填 0）和最早用款日（今天或以后），再筛选产品。"
        if suggestion := _suggest_budget(db, profile, budget, available, risk_limit, today):
            common["suggested_budget"] = suggestion
        return ToolResult({"status": "need_budget", "message": ask, "filtered_total": 0},
                          scrub({**common, "needs_budget": True, "items": [], "filtered": [], "filtered_total": 0, "reply": ask}))
    _set_question(ctx, None)
    funds = min(amount, max(0, available - retain))
    cands, examples = [], {}
    filtered_total = 0
    for p in all_products(db):
        if p.status != "on_sale":
            group, reason = "closed", "暂停销售"
        elif p.risk_level > profile.level:
            group = f"risk-{p.risk_level}"
            reason = f"风险等级 {RISK_LABEL[p.risk_level]}，高于你的风险承受能力 {LEVEL_LABEL[profile.level]}"
        elif p.risk_level > risk_limit:
            group, reason = "preference", "你希望偏稳，已排除 R3 及以上"
        elif p.min_purchase_fen > funds:
            group = "minimum"
            reason = f"起购金额 {fmt_yuan(p.min_purchase_fen)} 元，高于本次可投资预算 {fmt_yuan(funds)} 元"
        elif p.term_days > horizon:
            group, reason = "term", f"封闭 {p.term_days} 天，超过你的资金使用期限（约 {horizon} 天）"
        elif p.term_days + p.settle_days > horizon:
            earliest = today + timedelta(days=p.term_days + p.settle_days)
            group, reason = "settlement", f"预计最早 {earliest} 到账，晚于用款日 {due}"
        elif p.redeem_fee_bp and p.redeem_fee_days > horizon - p.settle_days:
            group = "fee"
            reason = f"持有不足 {p.redeem_fee_days} 天赎回要收 {wm.pct(p.redeem_fee_bp)} 赎回费，不适合短期内要用的钱"
        else:
            cands.append(p)
            continue
        filtered_total += 1
        if group not in examples and len(examples) < 8:
            examples[group] = {"code": p.code, "name": p.name, "reason": reason}
    filtered = list(examples.values())
    scores = _scores(cands, profile.level, horizon)
    ranked = sorted(cands, key=lambda p: (-scores[p.code], p.code))[:3]
    items = [{**_product_view(p), "score": scores[p.code], "reasons": _why(p, profile.level, horizon, purpose)}
             for p in ranked]
    diff = _diff(ranked[0], ranked[1]) if len(ranked) >= 2 else ""
    state = {k: v for k, v in (ctx.session.state or {}).items() if k != "shop_picks"}  # 「第一个」只认最近出的那张卡
    ctx.session.state = {**state, "wealth_picks": [p.code for p in ranked]}  # 「买第一个」按这个顺序找
    if ranked:
        reply = (f"按你的风险承受能力 {LEVEL_LABEL[profile.level]}，筛出 {len(cands)} 款可购产品，"
                 f"排在前面的是{'、'.join(p.name for p in ranked[:2])}。")
    else:
        reply = f"按你的风险承受能力 {LEVEL_LABEL[profile.level]}和资金条件，暂时没有合适的在售产品。"
        if filtered_total:
            reply += f"{filtered_total} 款不符合条件，原因示例见卡片。"
    weights = ("流动性 35%、风险匹配 25%、期限 20%、收益 10%、费率 10%" if horizon is not None and horizon <= 30
               else "收益 25%、风险匹配 25%、流动性 20%、期限 20%、费率 10%")
    condition = (f"拟投 {fmt_yuan(amount)} 元，可支配 {fmt_yuan(available)} 元，须留 {fmt_yuan(retain)} 元，"
                 f"按 {fmt_yuan(funds)} 元筛选，最早用款日 {due}（{horizon} 天后，按模拟自然日估算到账）")
    condition += "，偏稳" * prefers_steady + (f"，用于{purpose}" if purpose else "")
    card = scrub({**common, "items": items, "filtered": filtered, "filtered_total": filtered_total, "diff": diff, "weights": weights, "reply": reply,
                  "funds_fen": funds, "condition": condition})
    preference = "偏稳" if prefers_steady else "按测评等级推荐"
    return ToolResult({"profile": LEVEL_LABEL[profile.level], "summary": reply, "diff": diff,
                       "preference": f"{preference}，推荐风险上限 R{risk_limit}",
                       "items": [{k: i[k] for k in ("name", "risk", "yield_label", "yield", "term", "score")} for i in items],
                       "filtered": filtered, "filtered_total": filtered_total,
                       "note": "推荐卡已展示。请按 summary 回复，避免保本、稳赚、最好、首选等用语。"
                               "用户要买就调用 wealth_subscribe_propose，"
                               "用户用序号或指示词指代产品时，请在产品参数中照抄原话。"}, card)


# ---------- F-WM-03 对比 ----------

def _change_bp(value: Decimal, base: Decimal) -> Decimal:
    return (value / base - 1) * 10_000


def _cumulative_bp(values: list[Decimal]) -> list[float]:
    return [float(round(_change_bp(value, values[0]), 2)) for value in values]


def _compare_drawdown(values: list[Decimal]) -> int:
    peak, worst = values[0], 0.0
    for value in values:
        peak = max(peak, value)
        worst = max(worst, float(1 - value / peak) * 10_000)
    return round(worst)


def _compare_view(p: WealthProduct, values: list[Decimal], profile: RiskProfile | None) -> dict:
    # 基准取产品配置，浮动收益与 yield_ref 同口径，直接复用已算出的净值。
    if p.benchmark_low_bp is not None:
        label, text, bp = yield_ref(p)
    else:
        if p.risk_level == 1:
            label, bp = "7日年化（示例）", float(values[-1] / values[-8] - 1) * 10_000 * 365 / 7
        else:
            label, bp = "近一年收益率（示例）", float(values[-1] / values[0] - 1) * 10_000
        text = wm.pct(round(bp))

    return {"code": p.code, "name": p.name, "short": p.aliases[0] if p.aliases else p.name.removesuffix("（虚构）"),
            "kind": p.kind, "risk_level": p.risk_level, "risk": RISK_LABEL[p.risk_level],
            "yield_label": label, "yield": text, "yield_bp": round(bp), "term": _term_label(p),
            "liquidity": _liquidity_label(p), "min_purchase": fmt_yuan(p.min_purchase_fen), "fit": fit_of(p, profile)}


def compare_data(products: list[WealthProduct], profile: RiskProfile | None, *, include_trend: bool = False) -> dict:
    """共用对比数据。对话卡额外取近 3 月走势，两种区间均在净值取整前计算。"""
    today = _today()
    days = [today - timedelta(days=offset) for offset in range(365, -1, -1)]
    series = {"days": [d.isoformat() for d in days], "nav": {}, "cum_bp": {}, "yield7d_bp": {}, "per10k": {}}
    periods = [{"label": label, "days": length, "bp": {}}
               for label, length in (("近1月", 30), ("近3月", 91), ("近6月", 182), ("近1年", 365))]
    views, drawdowns, trend_bp = [], {}, {}
    for p in products:
        code = p.code
        values = [nav(p, day) for day in days]
        views.append(_compare_view(p, values, profile))
        series["nav"][code] = [float(round(value, 4)) for value in values]
        series["cum_bp"][code] = _cumulative_bp(values)
        if include_trend:
            trend_bp[code] = _cumulative_bp(values[-92:])
        for period in periods:
            period["bp"][code] = round(_change_bp(values[-1], values[-1 - period["days"]]))
        drawdowns[code] = _compare_drawdown(values)
        if p.kind == "现金管理类":
            # 窗口首日也有完整的 7 日年化与万份收益，只补算窗口之前的 7 天。
            history = [nav(p, days[0] - timedelta(days=i)) for i in range(7, 0, -1)] + values
            series["yield7d_bp"][code] = [round(_change_bp(v, history[i]) * 365 / 7) for i, v in enumerate(values)]
            series["per10k"][code] = [float(round(_change_bp(v, history[i + 6]), 4)) for i, v in enumerate(values)]
        else:
            series["yield7d_bp"][code] = series["per10k"][code] = None

    codes = [p.code for p in products]
    audience = [wm.audience(p.kind, p.term_days) for p in products]
    rows = [
        {"label": "产品类型", "values": [v["kind"] for v in views]},
        {"label": "风险等级", "values": [v["risk"] for v in views]},
        {"label": "收益参考", "values": [f"{v['yield_label']} {v['yield']}" for v in views]},
        {"label": "近一年最大回撤（示例）", "values": [wm.pct(drawdowns[code]) for code in codes]},
        {"label": "期限", "values": [v["term"] for v in views]},
        {"label": "流动性", "values": [v["liquidity"] for v in views]},
        {"label": "起购金额", "values": [f"{v['min_purchase']} 元" for v in views]},
        {"label": "费率", "values": [_fee_label(p) for p in products]},
        {"label": "是否适合你", "values": [v["fit"]["text"] for v in views]},
        {"label": "适合人群", "values": audience},
    ]
    result = {"codes": codes, "products": views, "rows": rows, "audience": audience,
              "conclusion": _compare_conclusion(products), "profile": _profile_view(profile), "series": series,
              "periods": periods, "return_1y_bp": periods[-1]["bp"], "drawdown_1y_bp": drawdowns, **_meta()}
    if include_trend:
        result["trend"] = {"days": series["days"][-92:], "cum_bp": trend_bp}
    return result


def _compare_conclusion(ps: list[WealthProduct]) -> str:
    lo, hi = min(ps, key=lambda p: (p.risk_level, p.code)), max(ps, key=lambda p: (p.risk_level, p.code))
    parts = []
    if lo.risk_level != hi.risk_level:
        parts.append(f"{lo.name}风险等级更低、净值更稳，{hi.name}风险等级更高，净值波动也更大")
    liquid = [p for p in ps if not p.term_days]
    if liquid and len(liquid) < len(ps):
        parts.append(f"{'、'.join(p.name for p in liquid)}可以随时赎回，其余在封闭期内不能取出")
    return ("；".join(parts) + "。" if parts else "") + "没有绝对的好坏，取决于这笔钱多久要用、能承受多大波动。"


@bank_tool(
    name="wealth.compare", domain="wealth", base_risk=Risk.GREEN,
    description="对比 2–4 款理财产品的收益参考、风险等级、期限、流动性、最大回撤、起购金额和费率，结论中立。"
                "用户问「A 和 B 哪个好」「有什么区别」或要求对比刚展示的产品时调用，保留用户原话里的指代。",
    capability="理财产品对比", examples=("活钱宝和稳盈30天哪个好",),
    parameters={"type": "object", "properties": {"products_text": _PRODUCT_PARAM}, "required": ["products_text"]},
)
def compare(ctx: ToolContext, products_text: str) -> ToolResult:
    if (r := _pick_confirm(ctx, products_text, "compare")) is not None:
        return r
    matches = find_products(ctx.db, products_text)
    return _compare_products(ctx, matches[:4], len(matches))


def _shown_listed(ctx: ToolContext) -> tuple[int, str]:
    """本会话刚展示的产品（最多 4 款），写成「第1个X、第2个Y」。"""
    state = ctx.session.state or {}
    codes = (state.get("wealth_shown", state.get("wealth_picks")) or [])[:4]
    shown = [p.name for code in codes if (p := ctx.db.get(WealthProduct, code))]
    return len(shown), "、".join(f"第{i}个{name}" for i, name in enumerate(shown, 1))


def _which_to_compare(ctx: ToolContext) -> str:
    """认不出要对比哪几款时的追问：刚展示过产品就列出来，让用户按序号或名称选。"""
    count, listed = _shown_listed(ctx)
    if count >= 2:
        return f"要对比哪几款？刚才展示的是{listed}。可以说「第一个和第三个」「后两个」或产品名。"
    return "要对比哪两款产品？可以说产品名，如「活钱宝和稳盈30天」。"


def _compare_products(ctx: ToolContext, matches: list[WealthProduct], requested_count: int) -> ToolResult:
    db = ctx.db
    if len(matches) < 2:
        return ToolResult({"status": "need_product", "ask": _which_to_compare(ctx)})
    data = compare_data(matches, latest_profile(db, ctx.user_id), include_trend=True)
    views = data["products"]
    names = [v["name"] for v in views]
    reply = f"已对比{'、'.join(names)}，各项指标见对比卡。没有绝对的好坏，取决于这笔钱多久要用、能承受多大波动。"
    if requested_count > 4:
        reply = f"你提到了 {requested_count} 款，只对比了前 4 款。" + reply
    card_keys = ("codes", "rows", "audience", "conclusion", "profile", "trend", "disclaimer", "source", "as_of")
    card = scrub({**{key: data[key] for key in card_keys}, "type": "wealth_compare", "products": names,
                  "short": [v["short"] for v in views], "reply": reply})
    facts = [{k: v[k] for k in ("name", "risk", "yield_label", "yield", "term", "liquidity")} for v in views]
    return ToolResult(scrub({"products": facts, "conclusion": card["conclusion"], "reply": card["reply"],
                             "note": "对比卡已展示。请中立说明差异，由用户自行选择。"}), card)


# ---------- F-WM-04 持仓与收益 ----------

def _lot(db: Session, h: WealthHolding, p: WealthProduct) -> dict:
    today = _today()
    value = wm.value_fen(h.units_c, nav(p))
    month_base_day = today.replace(day=1) - timedelta(days=1)
    base = h.principal_fen if h.purchased_at.date() > month_base_day else wm.value_fen(h.units_c, nav(p, month_base_day))
    closed = h.matures_on is not None and today < h.matures_on
    return {"id": h.id, "code": p.code, "name": p.name, "risk": RISK_LABEL[p.risk_level], "principal_fen": h.principal_fen,
            "value_fen": value, "income_fen": value - h.principal_fen, "month_income_fen": value - base,
            "held_days": (today - h.purchased_at.date()).days, "purchased_on": f"{h.purchased_at:%Y-%m-%d}",
            "status": f"封闭中，{h.matures_on:%Y-%m-%d} 到期" if closed else "可赎回", "redeemable": not closed,
            "matures_on": h.matures_on.isoformat() if closed else None, "on_sale": p.status == "on_sale"}


def _signed(fen: int) -> str:
    return ("+" if fen > 0 else "") + fmt_yuan(fen)


def _holding_lots(db: Session, user_id: int) -> list[tuple[WealthHolding, WealthProduct]]:
    rows = db.scalars(select(WealthHolding).where(WealthHolding.user_id == user_id, WealthHolding.status == "holding")
                      .order_by(WealthHolding.purchased_at, WealthHolding.id))
    return [(h, db.get(WealthProduct, h.product_code)) for h in rows]


@bank_tool(
    name="wealth.holdings", domain="wealth", base_risk=Risk.GREEN,
    description="查询理财持仓：每笔产品的本金、市值、累计收益、本月收益、是否在封闭期，以及合计。"
                "用户问「我的理财」「这个月赚了多少」「理财收益」时调用。",
    capability="查理财持仓和收益", examples=("我的理财这个月赚了多少",),
)
def holdings(ctx: ToolContext) -> ToolResult:
    lots = [_lot(ctx.db, h, p) for h, p in _holding_lots(ctx.db, ctx.user_id)]
    total = {k: sum(x[k] for x in lots) for k in ("principal_fen", "value_fen", "income_fen", "month_income_fen")}
    if lots:
        reply = (f"你持有 {len(lots)} 笔理财，市值合计 {fmt_yuan(total['value_fen'])} 元，"
                 f"本月收益 {_signed(total['month_income_fen'])} 元，累计收益 {_signed(total['income_fen'])} 元。")
    else:
        reply = "你目前没有持有理财产品。"
    items = [{"name": x["name"], "risk": x["risk"], "principal": fmt_yuan(x["principal_fen"]),
              "value": fmt_yuan(x["value_fen"]), "income": _signed(x["income_fen"]),
              "month_income": _signed(x["month_income_fen"]), "purchased_on": x["purchased_on"], "status": x["status"],
              "loss": x["income_fen"] < 0, "code": x["code"], "redeemable": x["redeemable"],
              "matures_on": x["matures_on"], "on_sale": x["on_sale"]} for x in lots]
    card = scrub({"type": "wealth_holdings", "items": items, "total_value": fmt_yuan(total["value_fen"]),
                  "total_principal": fmt_yuan(total["principal_fen"]), "total_income": _signed(total["income_fen"]),
                  "month_income": _signed(total["month_income_fen"]), "month": f"{_today():%Y-%m}", "reply": reply,
                  "note": "收益按当日净值估算，赎回时以实际成交为准。", **_meta()})
    return ToolResult({"summary": reply, "holdings": [{k: v for k, v in x.items() if k != "id"} for x in lots], **total},
                      card)


# ---------- F-WM-06 申购 🔴 ----------

def _picked_by_ordinal(ctx: ToolContext, i: int) -> WealthProduct | ToolResult:
    """按本会话最近一次推荐卡上的顺序找产品。"""
    codes = (ctx.session.state or {}).get("wealth_picks") or []
    if not codes:
        msg = "还没有给你推荐过产品。可以先说「推荐理财」，再说买第几个；也可以直接说产品名。"
        return ToolResult({"status": "product_not_found", "message": msg}, notice_card(msg, "warning"))
    if not -len(codes) <= i < len(codes):
        msg = f"刚才只推荐了 {len(codes)} 款产品，请说第 1 到第 {len(codes)} 个，或者直接说产品名。"
        return ToolResult({"status": "product_not_found", "message": msg}, notice_card(msg, "warning"))
    product = ctx.db.get(WealthProduct, codes[i])
    if product is None:
        msg = "这款产品已不可用，请重新说「推荐理财」或直接说产品名。"
        return ToolResult({"status": "product_not_found", "message": msg}, notice_card(msg, "warning"))
    return product


def _within_wealth_timeout(pending: dict) -> bool:
    try:
        return timedelta(0) <= now() - datetime.fromisoformat(pending["at"]) <= timedelta(minutes=30)
    except (KeyError, TypeError, ValueError):
        return False


def _expired_pick() -> ToolResult:
    return ToolResult({"status": "expired"}, notice_card("这个选项已经失效，请重新说一下要做什么。", "warning"))


def _reference_guidance(message: str) -> ToolResult:
    return ToolResult({"status": "need_wealth_reference", "message": message})


def _picked_by_demonstrative(ctx: ToolContext, count: int | None) -> list[WealthProduct] | ToolResult:
    state = ctx.session.state or {}
    # 旧会话只保存过推荐顺序。新会话以实际展示的产品为准，包括空的推荐结果。
    codes = (state.get("wealth_shown", state.get("wealth_picks")) or [])[:4]
    if not codes:
        return _reference_guidance("还没有给你展示可选的理财产品。可以先说「推荐理财」，或直接说产品名。")
    if count is not None and abs(count) > len(codes):
        return _reference_guidance(f"刚才只展示了 {len(codes)} 款理财产品，请调整款数或直接说产品名。")
    # 款数为负是从末尾数（「后两个」）
    products = [ctx.db.get(WealthProduct, code) for code in (codes[count:] if count is not None and count < 0 else codes[:count])]
    if any(p is None for p in products):
        return _reference_guidance("有产品已不可用，请重新说「推荐理财」或直接说产品名。")
    return products


def _pick_confirm(ctx: ToolContext, text: str, op: str, amount_text: str | None = None) -> ToolResult | None:
    """解析序号与指示词，沿用同一张产品确认卡和服务端暂存。
    ctx.wealth_model_pick 为真时，text 里的产品名是模型从上下文理解出来的，同样先出确认卡。"""
    state = ctx.session.state or {}
    pending = state.get("wealth_pick_pending")
    named = _named_mentions(ctx.db, text)
    ordinals = ordinal_mentions(text)
    demonstratives = wealth_demonstrative_mentions(text)
    user_text = ctx.user_texts[0] if ctx.user_texts else ""
    at = now().isoformat()
    model_pick = ctx.wealth_model_pick
    replay = (pending and pending.get("op") == op and not named and not ordinals and not demonstratives
              and not state.get("pending_question") and rule_intent(text).intent == "unknown")
    if pending:
        ctx.session.state = {k: v for k, v in state.items() if k != "wealth_pick_pending"}
    if replay:
        if not _within_wealth_timeout(pending):
            return _expired_pick()
        at, user_text = pending["at"], pending["user_text"]
        ordinals = ordinal_mentions(user_text)
        demonstratives = wealth_demonstrative_mentions(user_text)
        named = _named_mentions(ctx.db, user_text)
        model_pick = bool(pending.get("by_model"))
        if model_pick:  # 原话里没有产品，按暂存的产品重出同一张卡
            named = [(i, p) for i, code in enumerate(pending["codes"]) if (p := ctx.db.get(WealthProduct, code))]
        if op == "subscribe":
            amount_text = _subscription_amount_in(ctx.db, user_text)
    if op == "compare" and len(named) >= 2:
        demonstratives = []
    if model_pick:
        if not named or (op == "subscribe" and len(named) > 1):
            return None
        ordinals, demonstratives = [], []
    elif not (ordinals or demonstratives) or (op == "subscribe" and named):
        return None
    mentions = []
    for pos, _, count in demonstratives:
        products = _picked_by_demonstrative(ctx, count)
        if isinstance(products, ToolResult):
            return products
        if op == "subscribe" and len(products) > 1:
            return _reference_guidance("每次只能申购一款理财产品，请说出要买的产品名和金额。")
        mentions.extend((pos, p, p.name) for p in products)
    for pos, label, index in ordinals if op == "compare" else ordinals[:1]:
        product = _picked_by_ordinal(ctx, index)
        if isinstance(product, ToolResult):
            return product
        mentions.append((pos, product, f"{label}是{product.name}"))
    if op == "compare" or model_pick:
        mentions.extend((pos, p, p.name) for pos, p in named)

    picks = {}
    for _, p, label in sorted(mentions, key=lambda m: m[0]):
        picks.setdefault(p.code, (p, label))

    if op == "subscribe" and len(picks) > 1:
        return _reference_guidance("每次只能申购一款理财产品，请说出要买的产品名和金额。")
    if op == "compare" and len(picks) < 2:
        if demonstratives:
            return _reference_guidance("对比至少需要两款理财产品，请再说一款产品名。")
        return None

    requested_count = len(picks)
    selected = list(picks.values())[:4]
    codes = [p.code for p, _ in selected]
    if replay and pending["codes"] != codes:
        return _expired_pick()
    views = [_product_view(p) for p, _ in selected]
    names = [view["name"] for view in views]
    question = "你说的是这几款吗？" if op == "compare" else "你要买的是这款吗？"
    question += "，".join(label for _, label in selected) + "。"
    if requested_count > 4:
        question += f"你提到了 {requested_count} 款，本次只对比前 4 款。"
    label = "是这几款，开始对比" if op == "compare" else f"是这款，买{names[0]}"
    if amount_text and (amount := parse_amount(amount_text)) is not None:
        label += f" {fmt_yuan(amount)} 元"
    detail = "；".join(f"{v['name']}：{v['risk']}，{v['yield_label']}{v['yield']}" for v in views)
    pid = secrets.token_hex(6)
    card = clarify_card(question, [
        {"label": label, "detail": detail, "selection": {"type": "wealth_pick_confirm", "op": op, "codes": codes, "pid": pid}},
        {"label": "不是，我重新说", "selection": {"type": "wealth_pick_confirm", "op": "cancel", "pid": pid}},
    ])
    ctx.session.state = {**(ctx.session.state or {}), "wealth_pick_pending": {
        "op": op, "codes": codes, "amount_text": amount_text, "user_text": user_text,
        "at": at, "pid": pid, "requested_count": requested_count, "by_model": model_pick,
    }}
    return ToolResult({"status": "need_pick_confirm", "products": names,
                       "note": "产品确认卡已展示，等用户在卡上确认，不要自己继续对比或申购"}, scrub(card))


def _pick_product(ctx: ToolContext, text: str | None, pool: list[WealthProduct] | None = None,
                  verb: str = "申购") -> WealthProduct | ToolResult:
    if pool is not None and text and _CODE.fullmatch(text):
        found = [p for p in pool if p.code == text.upper()]
    else:
        found = find_products(ctx.db, text)
        if pool is not None:
            found = [p for p in found if p.code in {q.code for q in pool}]
    if len(found) == 1:
        return found[0]
    choices = found or pool or []
    names = "、".join(p.name.removesuffix("（虚构）") for p in choices[:4])
    if len(choices) > 4:
        names += "等"
    if found:
        return ToolResult({"status": "need_product", "ask": f"要{verb}哪一款？{names}。"})
    if pool is None and (shown := _shown_listed(ctx))[0]:
        # 模型照抄了「收益最高的那个」这类描述：列出刚展示的产品请用户再说，不回「没有找到」
        return ToolResult({"status": "need_product",
                           "ask": f"要{verb}哪一款？刚才展示的是{shown[1]}。可以说「买第一个，1万」或产品名。"})
    if pool is not None and not pool:
        msg = "你目前没有可以赎回的理财持仓。"
        return ToolResult({"status": "not_applicable", "message": msg}, notice_card(msg))
    msg = (f"你没有持有这款产品。可以{verb}的有：{names}。" if pool is not None
           else "没有找到这款产品。请提供产品全名或代码，如「活钱宝」或「WM01」。")
    return ToolResult({"status": "product_not_found", "message": msg}, notice_card(msg, "warning"))


@bank_tool(
    name="wealth.subscribe_propose", domain="wealth", base_risk=Risk.GREEN,
    description="申购（购买）理财产品，生成带风险揭示的确认卡，用户确认后还要人脸 + 短信验证。"
                "系统会做适当性校验：没测评或测评过期先展示问卷卡；产品风险等级高于用户风险承受能力会被直接拦截，你无法改变。"
                "没说金额就不填 amount_text，系统会追问。",
    capability="申购理财", examples=("买1万安享90天",),
    parameters={"type": "object", "properties": {"product_text": _PRODUCT_PARAM, "amount_text": _AMOUNT_PARAM},
                "required": ["product_text"]},
)
def propose_subscribe(ctx: ToolContext, product_text: str, amount_text: str | None = None) -> ToolResult:
    return subscribe_flow(ctx, product_text, amount_text)


def subscribe_flow(ctx: ToolContext, product_text: str, amount_text: str | int | None = None, *,
                   pick_confirmed: bool = False) -> ToolResult:
    """申购提议的主体。pick_confirmed=True：产品已经由用户在产品确认卡上确认，或是测评后系统接回，不再出产品确认卡。"""
    db = ctx.db
    amount_text = str(amount_text).strip() if amount_text not in (None, "") else None
    user_text = ctx.user_texts[0] if ctx.user_texts else ""
    bound_amount = _subscription_amount_in(db, user_text)
    if not pick_confirmed:
        r = _pick_confirm(ctx, product_text, "subscribe", bound_amount)
        if r is not None:
            return r
    picked = _pick_product(ctx, product_text)
    if isinstance(picked, ToolResult):
        return picked
    p = picked
    if p.status != "on_sale":
        msg = "该产品暂停销售，无法申购。"
        return ToolResult({"status": "blocked", "reason": msg}, notice_card(msg, "warning"))
    profile = latest_profile(db, ctx.user_id)
    if not _valid(profile):
        quiz = _quiz(ctx, suitability_problem(p, profile))
        if not bound_amount or parse_amount(amount_text or "") != parse_amount(bound_amount):
            amount_text = bound_amount
        ctx.session.state = {**ctx.session.state, "wealth_resume": {
            "code": p.code, "amount_text": amount_text, "user_text": user_text,
            "qid": ctx.session.state["risk_quiz"], "at": now().isoformat(),
        }}
        return quiz
    if p.risk_level > profile.level:  # 没说金额时提前告知；有金额时由策略引擎拦截（见 _subscribe_context）
        if not amount_text:
            msg = suitability_problem(p, profile) + "。可以说「推荐理财」看看适合你的产品。"
            return ToolResult({"status": "blocked", "reason": msg}, notice_card(msg, "error"))
    amount = parse_amount(amount_text) if amount_text else None
    if amount is None:
        _set_question(ctx, {"kind": "wealth", "op": "subscribe", "code": p.code})
        return ToolResult({"status": "need_amount", "product": p.name,
                           "ask": f"买多少？{p.name}起购 {fmt_yuan(p.min_purchase_fen)} 元。"})
    _set_question(ctx, None)
    if amount != parse_amount(bound_amount or ""):
        return ToolResult({"status": "amount_not_from_user", "message": "金额必须来自用户原话，请向用户确认金额"},
                          notice_card("请再说一下要买多少。", "warning"))
    acct = _debit(db, ctx.user_id)
    v = _product_view(p)
    fee = wm.bp_of(amount, p.sub_fee_bp)
    units = wm.units_for(amount - fee, nav(p))
    rows = [["产品", p.name], ["产品类型", p.kind], ["产品风险等级", RISK_LABEL[p.risk_level]],
            ["你的风险承受能力", f"{LEVEL_LABEL[profile.level]}（有效期至 {profile.expires_at:%Y-%m-%d}）"],
            ["期限", _term_label(p)], [v["yield_label"], v["yield"]],
            ["申购费", f"¥{fmt_yuan(fee)}" if fee else "免申购费"],
            ["份额确认", f"按当日净值 {nav(p):.4f} 确认，约 {Decimal(units) / 100:,.2f} 份"],
            ["扣款账户", f"{acct.name}（尾号{acct.card_tail}）"]]
    if p.term_days:
        rows.append(["到期日", f"{_today() + timedelta(days=p.term_days):%Y-%m-%d}，到期后 T+{p.settle_days} 到账"])
    else:
        rows.append(["赎回", _liquidity_label(p)])
    display = action_display(title="理财申购确认", verb="申购", summary=f"申购{p.name}{fmt_yuan(amount)}元", rows=rows,
                             amount_fen=amount, fields={"op": "subscribe", "product": p.code, "risk_level": p.risk_level,
                                                        "profile_level": profile.level})
    display["warning"] = scrub(_disclosure(p))
    args = {"product_code": p.code, "amount_fen": amount, "account_id": acct.id, "risk_level": p.risk_level,
            "sub_fee_bp": p.sub_fee_bp}
    return propose_action(ctx, tool="wealth.subscribe", args=args, display=display, data={
        "product": p.name, "risk": RISK_LABEL[p.risk_level], "profile": LEVEL_LABEL[profile.level],
        "amount_fen": amount, "fee_fen": fee, "disclosure": display["warning"]})


def _subscribe_context(db: Session, args: dict, env: PolicyEnv) -> PolicyContext:
    """申购的策略上下文：适当性（R ≤ C、测评有效）、在售、起购金额、扣款账户。提议和执行前重新校验都走这里。"""
    p = db.get(WealthProduct, args["product_code"])
    acct = db.get(Account, args["account_id"])
    if p is None or p.status != "on_sale":
        problem = "该产品暂停销售"
    elif acct is None or acct.user_id != env.user_id or acct.kind != "debit":
        problem = "扣款账户校验失败"
    elif acct.status != "active":
        problem = "扣款账户状态不允许申购"
    elif args.get("sub_fee_bp") != p.sub_fee_bp:
        problem = "申购费用已调整，请重新核对"
    elif args.get("risk_level") != p.risk_level:
        problem = "产品风险等级已调整，请重新发起申购"
    elif problem := suitability_problem(p, latest_profile(db, env.user_id)):
        pass
    elif args["amount_fen"] > _spendable(db, acct, env.exclude):
        problem = "扣款账户可用余额不足（已计入待办预占）"
    elif args["amount_fen"] < p.min_purchase_fen:
        problem = f"{p.name}起购金额 {fmt_yuan(p.min_purchase_fen)} 元"
    return base_context(db, env, tool="wealth.subscribe", amount_fen=args["amount_fen"], block_reason=problem,
                        facts={"op": "subscribe", "product_risk": p.risk_level if p else 0})


@bank_tool(
    name="wealth.subscribe", domain="wealth", base_risk=Risk.RED, side_effect=True, llm_visible=False, moves_money=True,
    policy_context=_subscribe_context, description="申购理财。只能由工具网关凭执行令牌调用。",
)
def subscribe(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    p = db.get(WealthProduct, args["product_code"])
    h = ownership.replay(db, WealthHolding, idempotency_key, user_id)
    if h is None:  # 幂等：同一个动作只扣一次款、只记一笔持仓
        if p is None or p.status != "on_sale":
            raise LedgerError("该产品暂停销售")
        if problem := suitability_problem(p, latest_profile(db, user_id)):
            raise LedgerError(f"适当性校验未通过：{problem}")
        if p.risk_level != args["risk_level"] or args["amount_fen"] < p.min_purchase_fen:
            raise LedgerError("产品风险或起购条件已变化，请重新申购")
        acct = db.get(Account, args["account_id"])
        if acct is None or acct.user_id != user_id or acct.kind != "debit" or acct.status != "active":
            raise LedgerError("扣款账户校验失败")
        if args.get("sub_fee_bp") != p.sub_fee_bp:
            raise LedgerError("申购费用已调整，请重新核对")
        amount = args["amount_fen"]
        fee = wm.bp_of(amount, p.sub_fee_bp)
        post(db, account=acct, direction="out", amount_fen=amount, counterparty=f"理财申购·{p.name}",
             contra_code=f"WEALTH:{p.code}", category="理财", channel="agent", idempotency_key=idempotency_key)
        at = now()
        h = WealthHolding(user_id=user_id, product_code=p.code, units_c=wm.units_for(amount - fee, nav(p, at.date())),
                          principal_fen=amount, purchased_at=at, idempotency_key=idempotency_key,
                          matures_on=(at + timedelta(days=p.term_days)).date() if p.term_days else None)
        db.add(h)
        db.flush()
    txn = ownership.replay(db, Transaction, idempotency_key, user_id)
    rows = [["确认份额", f"{Decimal(h.units_c) / 100:,.2f} 份"], ["确认净值", f"{nav(p, h.purchased_at.date()):.4f}"]]
    if h.matures_on:
        rows.append(["到期日", f"{h.matures_on:%Y-%m-%d}"])
    rows += [["流水号", txn.txn_no], ["时间", f"{txn.created_at:%Y-%m-%d %H:%M:%S}"]]
    return {"status": "succeeded", "txn_no": txn.txn_no, "receipt_rows": rows}


# ---------- F-WM-07 赎回 🔴 ----------

def _lot_details(db: Session, p: WealthProduct, plan: list[list[int]], user_id: int, target_fen: int = 0) -> list[dict]:
    """按计划（[[持仓 id, 份额], ...]）和当日净值算每笔的赎回金额、成本、赎回费。持仓不符时抛 LedgerError。
    target_fen：按金额赎回时用户要的金额。份额向上取整会多出一两分钱，从最后一笔扣掉，赎回金额与用户说的一致。"""
    today, unit_nav, out = _today(), nav(p), []
    if not plan or len({lot_id for lot_id, _ in plan}) != len(plan):
        raise LedgerError("赎回批次无效")
    for lot_id, units in plan:
        if units <= 0:
            raise LedgerError("赎回份额必须大于零")
        h = db.get(WealthHolding, lot_id)
        if h is None or h.user_id != user_id or h.product_code != p.code or h.status != "holding" or h.units_c < units:
            raise LedgerError("持仓已变化")
        if h.matures_on and today < h.matures_on:
            raise LedgerError(f"{p.name}还在封闭期，{h.matures_on:%Y-%m-%d} 到期")
        gross = wm.value_fen(units, unit_nav)
        principal = h.principal_fen if units == h.units_c else int(
            (Decimal(h.principal_fen) * units / h.units_c).to_integral_value())
        held = (today - h.purchased_at.date()).days
        fee = wm.bp_of(gross, p.redeem_fee_bp) if p.redeem_fee_bp and held < p.redeem_fee_days else 0
        out.append({"lot": h, "units": units, "gross": gross, "principal": principal, "fee": fee, "held": held})
    if target_fen and out and (extra := sum(d["gross"] for d in out) - target_fen) > 0:
        last = out[-1]
        last["gross"] -= extra
        last["fee"] = wm.bp_of(last["gross"], p.redeem_fee_bp) if last["fee"] else 0
    return out


def _totals(details: list[dict]) -> dict:
    t = {k: sum(d[k] for d in details) for k in ("units", "gross", "principal", "fee")}
    return t | {"net": t["gross"] - t["fee"], "pnl": t["gross"] - t["principal"]}


def _rule(rule_id: str) -> dict:
    return next(r for r in load_rules()["rules"] if r["id"] == rule_id)


_SERIES_NAME = re.compile(r"言行(.+?)(日开|\d+天)(\d+号)（虚构）")
# 系列名可能带中文数字（「四季配置」），找赎回金额前和产品期限、期数一起去掉
_SERIES_NAMES = sorted({m[1] for p in wm.PRODUCTS if (m := _SERIES_NAME.fullmatch(p.name))}, key=len, reverse=True)


def _redeem_amount_source(db: Session, text: str) -> str:
    text = _CODE.sub(" ", _clean(db, text))  # 没认出的代码（WM999）也不能读成金额
    for series in _SERIES_NAMES:
        text = text.replace(series, " ")
    return re.sub(r"\d+\s*[天号]", " ", text)


def _redeem_amount_in(db: Session, text: str) -> str | None:
    return card_amount_text(_redeem_amount_source(db, text))


def _redeem_holdings(ctx: ToolContext) -> dict[WealthProduct, list[WealthHolding]]:
    holdings = {}
    for h, p in _holding_lots(ctx.db, ctx.user_id):
        holdings.setdefault(p, []).append(h)
    return holdings


def _redeem_fuzzy_hits(text: str, held: list[WealthProduct]) -> list[WealthProduct]:
    hits = []
    for p in held:
        name = _SERIES_NAME.fullmatch(p.name)
        if not name:
            continue
        series, tenor, issue = name.groups()
        for fragment in re.finditer(re.escape(series) + r"\s*(日开|\d+\s*天)?\s*(\d+\s*号)?", text):
            said_tenor, said_issue = (re.sub(r"\s", "", g) if g else None for g in fragment.groups())
            if said_tenor in (None, tenor) and said_issue in (None, issue):
                hits.append(p)
                break
    return hits


def _redeemable_lots(lots: list[WealthHolding]) -> list[WealthHolding]:
    today = _today()
    return [h for h in lots if h.matures_on is None or h.matures_on <= today]


def _redeem_pick(ctx: ToolContext, hits: list[WealthProduct],
                 holdings: dict[WealthProduct, list[WealthHolding]], user_text: str, at: str | None = None) -> ToolResult:
    pid = secrets.token_hex(6)
    codes, options = [], []
    for p in hits or holdings:
        lots = holdings[p]
        ready = _redeemable_lots(lots)
        if ready:
            unit_nav = nav(p)
            available = sum(wm.value_fen(h.units_c, unit_nav) for h in ready)
            detail = f"可赎回约 {fmt_yuan(available)} 元"
        elif hits:
            due = min(h.matures_on for h in lots)
            detail = f"可赎回 0.00 元（封闭中，{due:%Y-%m-%d} 到期）"
        else:
            continue
        codes.append(p.code)
        options.append({"label": p.name, "detail": detail, "selection": {
            "type": "wealth_pick_confirm", "op": "redeem", "pid": pid, "code": p.code}})
    if not options:
        msg = "你目前没有可以赎回的理财持仓。"
        return ToolResult({"status": "not_applicable", "message": msg}, notice_card(msg))
    _set_question(ctx, None)  # 旧的金额追问作废，免得单独回个金额就接回别的产品
    # 金额和全赎意图只取用户原话，不取模型参数
    ctx.session.state = {**(ctx.session.state or {}), "wealth_redeem_pick_pending": {
        "pid": pid, "codes": codes, "at": at or now().isoformat(), "user_text": user_text,
        "amount_text": _redeem_amount_in(ctx.db, user_text), "redeem_all": bool(_ALL.search(user_text)),
    }}
    question = "你要赎回哪一款？" if hits else "没有找到对应的持仓，你要赎回哪一款？"
    return ToolResult({"status": "need_redeem_pick", "products": [opt["label"] for opt in options],
                       "note": "赎回澄清卡已展示，等用户在卡上选择，不要替用户选择或继续赎回"},
                      scrub(clarify_card(question, options)))


@bank_tool(
    name="wealth.redeem_propose", domain="wealth", base_risk=Risk.GREEN,
    description="赎回理财到本人借记卡，生成确认卡，展示赎回金额、赎回费、到账时间和盈亏。封闭期内不能赎回。"
                "任何金额均须逐笔确认并完成人脸和短信验证。没说金额也没说全部就都不填，系统会追问。",
    capability="赎回理财", examples=("赎回1万活钱宝",),
    parameters={"type": "object", "properties": {
        "product_text": _PRODUCT_PARAM, "amount_text": _AMOUNT_PARAM,
        "redeem_all": {"type": "boolean", "description": "用户说全部赎回、都取出来时填 true"},
    }, "required": ["product_text"]},
)
def propose_redeem(ctx: ToolContext, product_text: str, amount_text: str | None = None,
                   redeem_all: bool = False) -> ToolResult:
    if any(opt.get("selection", {}).get("op") == "redeem"
           for card in ctx.cards if card["type"] == "clarify" for opt in card["options"]):
        return ToolResult({"status": "need_redeem_pick", "note": "等用户在卡上选择，不要继续赎回"})
    state = ctx.session.state or {}
    pending = state.get("wealth_redeem_pick_pending")
    if pending:
        ctx.session.state = {k: v for k, v in state.items() if k != "wealth_redeem_pick_pending"}
    holdings = _redeem_holdings(ctx)
    held = list(holdings)
    user_text = ctx.user_texts[0] if ctx.user_texts else ""
    if held and user_text and user_text != product_text:
        if _CODE.search(user_text) or find_products(ctx.db, user_text) or any(s in user_text for s in _SERIES_NAMES):
            # 用户原话说了产品：按原话识别，模型不能换成别的持仓，也不能替用户点选
            product_text = user_text
        elif pending and _within_wealth_timeout(pending):
            # 澄清卡还没点（「继续」）：按原话和原时限重出同一张卡
            hits = [p for p in held if p.code in pending["codes"]]
            return _redeem_pick(ctx, hits, holdings, pending["user_text"], pending["at"])
    picked = _pick_product(ctx, product_text, held, verb="赎回")
    if isinstance(picked, ToolResult):
        if picked.data["status"] != "product_not_found" or not held:
            return picked
        hits = _redeem_fuzzy_hits(product_text or "", held)
        if len(hits) != 1:
            return _redeem_pick(ctx, hits, holdings, user_text)
        picked = hits[0]
    return _redeem_product(ctx, picked, holdings[picked], amount_text, redeem_all)


def _redeem_product(ctx: ToolContext, p: WealthProduct, lots: list[WealthHolding],
                    amount_text: str | None, redeem_all: bool) -> ToolResult:
    db = ctx.db
    ready = _redeemable_lots(lots)
    if not ready:
        due = min(h.matures_on for h in lots)
        msg = f"{p.name}还在封闭期，{due:%Y-%m-%d} 到期后自动赎回到你的账户，期间不能提前赎回。"
        return ToolResult({"status": "not_redeemable", "message": msg}, notice_card(msg))
    unit_nav = nav(p)
    available = sum(wm.value_fen(h.units_c, unit_nav) for h in ready)
    target = 0
    if redeem_all:
        plan = [[h.id, h.units_c] for h in ready]
    else:
        amount = parse_amount(amount_text) if amount_text else None
        if amount is None:
            _set_question(ctx, {"kind": "wealth", "op": "redeem", "code": p.code})
            return ToolResult({"status": "need_amount", "product": p.name, "available_fen": available,
                               "ask": f"赎回多少？{p.name}当前可赎回约 {fmt_yuan(available)} 元，也可以说「全部」。"})
        if not any(amount in amounts_in(_redeem_amount_source(db, t)) for t in ctx.user_texts):
            return ToolResult({"status": "amount_not_from_user", "message": "金额必须来自用户原话，请向用户确认金额"},
                              notice_card("请再说一下要赎回多少。", "warning"))
        if amount > available:
            msg = f"{p.name}当前最多可赎回约 {fmt_yuan(available)} 元，可以说「全部赎回」。"
            return ToolResult({"status": "over_available", "message": msg, "available_fen": available},
                              notice_card(msg, "warning"))
        target, need, plan = amount, wm.units_to_cover(amount, unit_nav), []
        for h in ready:  # 先买先赎
            if need <= 0:
                break
            take = min(h.units_c, need)
            plan.append([h.id, take])
            need -= take
    _set_question(ctx, None)
    acct = _debit(db, ctx.user_id)
    details = _lot_details(db, p, plan, ctx.user_id, target)
    t = _totals(details)
    whole = all(d["units"] == d["lot"].units_c for d in details) and len(details) == len(ready)
    rows = [["产品", p.name], ["赎回份额", f"{Decimal(t['units']) / 100:,.2f} 份（{'全部' if whole else '部分'}）"],
            ["参考净值", f"{unit_nav:.4f}（{_today():%Y-%m-%d}）"], ["赎回金额", f"¥{fmt_yuan(t['gross'])}"]]
    for d in details:
        h = d["lot"]
        rows.append([f"批次 {h.id}（{h.purchased_at:%Y-%m-%d}）",
                     f"{Decimal(d['units']) / 100:,.2f} 份，赎回费 ¥{fmt_yuan(d['fee'])}"])
    rows.append(["预计净到账", f"¥{fmt_yuan(t['net'])}"])
    if not t["fee"]:
        rows.append(["赎回费", "¥0.00"])
    else:
        rows.append(["赎回费", f"¥{fmt_yuan(t['fee'])}（持有不足 {p.redeem_fee_days} 天，按 {wm.pct(p.redeem_fee_bp)} 收取）"])
    rows += [["这部分盈亏", f"{'亏损' if t['pnl'] < 0 else '收益'} ¥{fmt_yuan(abs(t['pnl']))}"],
             ["到账账户", f"{acct.name}（尾号{acct.card_tail}）"],
             ["到账时间", "实时到账" if p.settle_days == 0 else f"T+{p.settle_days}（模拟环境确认后即时入账）"]]
    display = action_display(title="理财赎回确认", verb="赎回", summary=f"赎回{p.name}，预计到账{fmt_yuan(t['net'])}元",
                             rows=rows, amount_fen=t["net"], fields={"op": "redeem", "product": p.code})
    if t["pnl"] < 0 or t["fee"]:
        display["warning"] = "提示：" + "；".join(x for x in (
            f"按当前净值赎回，这部分亏损 ¥{fmt_yuan(-t['pnl'])}" if t["pnl"] < 0 else "",
            f"提前赎回要收赎回费 ¥{fmt_yuan(t['fee'])}" if t["fee"] else "") if x) + "。赎回后不能撤销。"
    args = {"product_code": p.code, "lots": plan, "target_fen": target, "account_id": acct.id,
            "quote": [t["gross"], t["fee"], t["net"], p.settle_days]}
    return propose_action(ctx, tool="wealth.redeem", args=args, display=display, data={
        "product": p.name, "gross_fen": t["gross"], "fee_fen": t["fee"], "net_fen": t["net"], "pnl_fen": t["pnl"]})


def _redeem_context(db: Session, args: dict, env: PolicyEnv) -> PolicyContext:
    """赎回的策略上下文：持仓没变、不在封闭期；按当日净值重新算赎回费、盈亏和金额，显示这笔赎回的风险提示。"""
    p = db.get(WealthProduct, args["product_code"])
    acct = db.get(Account, args["account_id"])
    facts, problem = {"op": "redeem"}, None
    if p is None or acct is None or acct.user_id != env.user_id or acct.kind != "debit":
        problem = "产品或到账账户校验失败"
    else:
        try:
            t = _totals(_lot_details(db, p, args["lots"], env.user_id, args["target_fen"]))
            if args.get("quote") != [t["gross"], t["fee"], t["net"], p.settle_days]:
                problem = "赎回报价已变化，请重新核对费用、净额和到账时间"
            facts |= {"early_fee": t["fee"] > 0, "at_loss": t["pnl"] < 0,
                      "large": t["gross"] >= _rule("wealth_redeem_large")["min_fen"]}
        except LedgerError as e:
            problem = str(e)
    return base_context(db, env, tool="wealth.redeem", block_reason=problem, facts=facts)


@bank_tool(
    name="wealth.redeem", domain="wealth", base_risk=Risk.RED, side_effect=True, llm_visible=False,
    policy_context=_redeem_context, description="赎回理财到本人账户。只能由工具网关凭执行令牌调用。",
)
def redeem(db: Session, args: dict, *, idempotency_key: str, user_id: int) -> dict:
    p = db.get(WealthProduct, args["product_code"])
    txn = ownership.replay(db, Transaction, idempotency_key, user_id)
    if txn is None:  # 幂等：同一个动作只入账一次
        acct = db.get(Account, args["account_id"])
        if p is None or acct is None or acct.user_id != user_id or acct.kind != "debit":
            raise LedgerError("产品或到账账户校验失败")
        details = _lot_details(db, p, args["lots"], user_id, args["target_fen"])
        t = _totals(details)
        if args.get("quote") != [t["gross"], t["fee"], t["net"], p.settle_days]:
            raise LedgerError("赎回报价已变化，请重新核对费用、净额和到账时间")
        for d in details:
            h = d["lot"]
            h.units_c -= d["units"]
            h.principal_fen -= d["principal"]
            if h.units_c == 0:
                h.status, h.principal_fen = "redeemed", 0
        txn = post(db, account=acct, direction="in", amount_fen=t["net"], counterparty=f"理财赎回·{p.name}",
                   contra_code=f"WEALTH:{p.code}", category="理财", channel="agent", idempotency_key=idempotency_key,
                   memo=f"赎回金额{fmt_yuan(t['gross'])}元，赎回费{fmt_yuan(t['fee'])}元")
    return {"status": "succeeded", "txn_no": txn.txn_no,
            "receipt_rows": [["实际到账", f"¥{fmt_yuan(txn.amount_fen)}"], ["流水号", txn.txn_no],
                             ["时间", f"{txn.created_at:%Y-%m-%d %H:%M:%S}"]]}


# ---------- 规则兜底（模型不可用时）----------

_ALL = re.compile(r"全部|全赎|都赎|所有|全都|清仓")


def rule_turn(ctx: ToolContext, intent, text: str, other_business: Callable[[str], bool] | None = None) -> str | None:
    """理财意图，以及「买多少」「赎回多少」追问的回答。不是理财相关的话返回 None。"""
    db = ctx.db
    if intent.intent == "wealth":
        match intent.slots["op"]:
            case "assess":
                r = assessment(ctx)
            case "recommend":
                r = recommend(ctx, horizon_text=text, amount_text=amount_text_in(db, text))
            case "compare":
                r = compare(ctx, text)
            case "holdings":
                r = holdings(ctx)
            case "subscribe":
                r = propose_subscribe(ctx, text, _subscription_amount_in(db, text))
            case "redeem":
                r = propose_redeem(ctx, text, _redeem_amount_in(db, text), redeem_all=bool(_ALL.search(text)))
            case _:
                return None
        return _rule_text(ctx, r)
    if intent.intent != "unknown":
        return None
    state = ctx.session.state or {}
    pq = state.get("pending_question") or {}
    if not pq and "wealth_picks" in state and not state.get("shop_picks"):
        label = text.strip().rstrip("。！？.!?，,；;…").strip()
        mentions = ordinal_mentions(label)
        if len(mentions) == 1 and mentions[0][1] == label:
            product = _picked_by_ordinal(ctx, mentions[0][2])
            if isinstance(product, ToolResult):
                return _rule_text(ctx, product)
            msg = f"{label}是{product.name}。要买可以说「买{label} 1万」，要对比可以说「第一个和第二个哪个好」。"
            return _rule_text(ctx, ToolResult({}, notice_card(msg)))
    if pq.get("kind") != "wealth":
        return None
    if pq["op"] == "recommend":
        return _rule_text(ctx, recommend(ctx)) if budget_followup(ctx, text, other_business) else None
    code = pq["code"]
    amount = amount_text_in(db, text)
    if pq["op"] == "redeem" and _ALL.search(text):
        return _rule_text(ctx, propose_redeem(ctx, code, redeem_all=True))
    if not amount:
        return None
    if pq["op"] == "subscribe":
        p = db.get(WealthProduct, code)
        return _rule_text(ctx, propose_subscribe(ctx, p.name, amount))
    return _rule_text(ctx, propose_redeem(ctx, code, amount))


def pick_confirm_turn(ctx: ToolContext, selection: dict) -> str:
    """锁定会话并消费一次暂存，确认后的操作仅使用服务端保存的产品与金额。"""
    ctx.db.refresh(ctx.session, ["state"], with_for_update=True)
    state = dict(ctx.session.state or {})
    if selection.get("op") == "redeem":
        pending = state.get("wealth_redeem_pick_pending")
        if not pending or selection.get("pid") != pending["pid"]:
            return _rule_text(ctx, _expired_pick())
        del state["wealth_redeem_pick_pending"]
        ctx.session.state = state
        code = selection.get("code")
        if not _within_wealth_timeout(pending) or code not in pending["codes"]:
            return _rule_text(ctx, _expired_pick())
        for p, lots in _redeem_holdings(ctx).items():
            if p.code == code:
                ctx.user_texts = [pending["user_text"], *ctx.user_texts]
                return _rule_text(ctx, _redeem_product(ctx, p, lots, pending["amount_text"], pending["redeem_all"]))
        msg = "你已不再持有这款产品，当前无法赎回。"
        return _rule_text(ctx, ToolResult({"status": "not_redeemable", "message": msg}, notice_card(msg)))
    pending = state.get("wealth_pick_pending")
    if not pending or not pending.get("pid") or selection.get("pid") != pending["pid"]:
        return _rule_text(ctx, _expired_pick())
    del state["wealth_pick_pending"]
    ctx.session.state = state
    if not _within_wealth_timeout(pending):
        return _rule_text(ctx, _expired_pick())
    op = selection.get("op")
    if op == "cancel":
        msg = "好的，请直接说产品名，比如「活钱宝和稳盈30天哪个好」或「买稳盈30天 1万」。"
        return _rule_text(ctx, ToolResult({}, notice_card(msg)))
    if op != pending["op"] or selection.get("codes") != pending["codes"]:
        return _rule_text(ctx, _expired_pick())
    products = [ctx.db.get(WealthProduct, code) for code in pending["codes"]]
    if any(p is None for p in products):
        return _rule_text(ctx, _expired_pick())
    if op == "compare":
        return _rule_text(ctx, _compare_products(ctx, products, pending.get("requested_count", len(products))))
    ctx.user_texts = [pending["user_text"], *ctx.user_texts]
    return _rule_text(ctx, subscribe_flow(ctx, products[0].name, pending["amount_text"], pick_confirmed=True))


def buy_from_card(ctx: ToolContext, selection: dict) -> str:
    """产品详情卡上点「申购」：和说「买 1 万安享90天」走同一个提议工具，同样的适当性校验、风险揭示、确认卡和强验证。
    金额是用户在卡片上自己填的，算作用户原话，参与金额来源校验。"""
    p = ctx.db.get(WealthProduct, str(selection.get("code") or "")[:8])
    if p is None:
        ctx.cards.append(notice_card("没有找到这款产品，请重新打开推荐列表。", "warning"))
        return "没有找到这款产品，请重新打开推荐列表。"
    amount_text = str(selection.get("amount_text") or "").strip()[:20] or None
    ctx.user_texts = [amount_text] if amount_text else []
    return _rule_text(ctx, propose_subscribe(ctx, p.name, amount_text))


def redeem_from_card(ctx: ToolContext, selection: dict) -> str:
    p = ctx.db.get(WealthProduct, str(selection.get("code") or "")[:8])
    if p is None:
        return _rule_text(ctx, ToolResult({}, notice_card("没有找到这款产品，请重新查询持仓。", "warning")))
    held = ctx.db.scalar(select(WealthHolding.id).where(
        WealthHolding.user_id == ctx.user_id, WealthHolding.product_code == p.code,
        WealthHolding.status == "holding").limit(1))
    if held is None:
        return _rule_text(ctx, ToolResult({}, notice_card("你已没有该产品持仓，请重新查询持仓。", "warning")))
    ctx.user_texts = []
    return _rule_text(ctx, propose_redeem(ctx, p.code))


def product_detail(db: Session, user_id: int, code: str) -> dict | None:
    """产品详情（只读）：卡片上点开看。净值走势、各期收益、回撤、费用、风险揭示，以及这位用户能不能买、扣款账户余额。"""
    p = db.get(WealthProduct, code)
    if p is None:
        return None
    today = _today()
    series = [{"day": f"{d:%m-%d}", "nav": float(nav(p, d))} for d in (today - timedelta(days=30 * k) for k in range(12, -1, -1))]
    returns = [[label, wm.pct(round(_return_bp(p, days)))] for label, days in (("近1月", 30), ("近3月", 91), ("近1年", 365))]
    profile = latest_profile(db, user_id)
    acct = _debit(db, user_id)
    available = _spendable(db, acct)
    problem = "该产品暂停销售" if p.status != "on_sale" else suitability_problem(p, profile)
    v = _product_view(p)
    rows = [["条款日期", today.isoformat()], ["产品代码", p.code], ["产品类型", p.kind], ["风险等级", v["risk"]], [v["yield_label"], v["yield"]],
            ["期限", v["term"]], ["流动性", v["liquidity"]], ["起购金额", f"¥{v['min_purchase']}"], ["费用", v["fee"]],
            ["最新净值", f"{nav(p):.4f}（{today:%Y-%m-%d}）"], ["近一年最大回撤", wm.pct(round(_drawdown_bp(p)))]]
    return scrub({**v, "intro": p.intro, "rows": rows, "returns": returns, "series": series,
                  "disclosure": _disclosure(p), "can_buy": problem is None, "problem": problem,
                  "profile": _profile_view(profile), "min_purchase_fen": p.min_purchase_fen,
                  "account": {"name": acct.name, "tail": acct.card_tail, "balance": fmt_yuan(available),
                              "balance_fen": available}, **_meta()})


def _rule_text(ctx: ToolContext, r: ToolResult) -> str:
    if r.card:
        ctx.cards.append(r.card)
        if r.card["type"] == "clarify":
            return r.card["question"]
    status = r.data.get("status")
    if status in ("need_amount", "need_product"):
        return r.data["ask"]
    if status == "pending_confirmation":
        red = auth_reply(r.card or {})
        lead = "请先阅读确认卡上的风险揭示，核对无误后点击确认。" if "disclosure" in r.data else "请核对确认卡，无误后点击确认。"
        return lead + red
    if r.card and r.card["type"] == "notice":
        return r.card["text"]
    return (r.card or {}).get("reply") or r.data.get("message") or "好的。"


def product_list(products: list[WealthProduct], profile: RiskProfile | None) -> dict:
    """列出全部理财产品和当前用户的风险适当性。"""
    items = []
    for p in products:
        yield_label, yield_text, _ = yield_ref(p)
        items.append({"code": p.code, "name": p.name, "short": p.aliases[0] if p.aliases else p.name.removesuffix("（虚构）"),
                      "aliases": p.aliases, "kind": p.kind, "risk_level": p.risk_level, "risk": RISK_LABEL[p.risk_level],
                      "term_days": p.term_days, "term": _term_label(p), "min_purchase_fen": p.min_purchase_fen,
                      "min_purchase": fmt_yuan(p.min_purchase_fen), "yield_label": yield_label, "yield": yield_text,
                      "on_sale": p.status == "on_sale", "fit": fit_of(p, profile)})
    return scrub({"profile": _profile_view(profile), "items": items})
