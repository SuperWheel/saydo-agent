"""HTTP 接口。M0 没有登录，固定使用演示用户（DEMO_USER_ID）。"""

import hmac
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import agentic_setup, audit, clock, embedding_setup, llm_setup, payments, rerank_setup, wecom_setup
from ..agent.loop import handle_turn
from ..auth import actions, entry, login, session
from ..calendar import wait_for_calendar
from ..channels import take_handoff, wecom
from ..config import get_settings
from ..core_mock.ledger import is_balanced, ledger_balance
from ..core_mock.seed import seed
from ..db import Base, admit_write, get_db, get_read_db, new_session
from ..flags import kill_switch_on, set_flag
from ..models import (Account, AuditLog, ImHandoff, PaymentMandate, PendingAction, User, WealthProduct,
                      new_session_ver)
from ..money import fmt_yuan
from ..security import breaker, ownership, support
from ..tools.bill import DETAIL_MAX_DAYS, txn_detail
from ..tools import card as card_tools
from ..tools.wealth import all_products, compare_data, latest_profile, product_detail, product_list, scrub
from ..tools.automation import pot_txns
from ..tools.transfer import transfer_receipt
from ..welcome import get_welcome



def require_admin(x_admin_password: str = Header(default="")) -> None:
    """运营后台口令（ADMIN_PASSWORD）。没设口令时只在演示模式下开放，页面上会提示。"""
    s = get_settings()
    if s.admin_password:
        if not hmac.compare_digest(x_admin_password.encode(), s.admin_password.encode()):
            raise HTTPException(401, "需要运营后台口令")
    elif not s.demo_mode or s.auth_mode == "session":
        raise HTTPException(403, "运营后台未设口令：请在 .env 里设置 ADMIN_PASSWORD")


_LOGIN_REQUIRED = {"X-Login-Required": "1"}  # 前端据此回到登录页


def current_user_id(request: Request, db: Session = Depends(get_db)) -> int:
    """当前用户。AUTH_MODE=demo（默认）固定为 DEMO_USER_ID；AUTH_MODE=session 从登录会话取用户，
    并核对用户仍存在、会话版本和用户记录一致（退出登录后旧会话作废）。未登录抛 401。"""
    s = get_settings()
    if s.auth_mode != "session":
        return s.demo_user_id
    claims = session.read(request)
    if claims is None:
        raise HTTPException(401, "请先登录", headers=_LOGIN_REQUIRED)
    user = db.get(User, claims["uid"])
    if user is None or user.session_ver != claims.get("ver"):
        raise HTTPException(401, "登录已失效，请重新登录", headers=_LOGIN_REQUIRED)
    return user.id


def require_entry(x_entry_token: str = Header(default=""), db: Session = Depends(get_db),
                  user_id: int = Depends(current_user_id)) -> None:
    """进入前人脸核身（auth/entry.py）：/api 的业务接口都要带进入凭证。ENTRY_FACE_REQUIRED=false 时不校验。"""
    if not get_settings().entry_face_required:
        return
    try:
        entry.check(db, x_entry_token, user_id)
    except entry.EntryError as e:
        raise HTTPException(401, str(e), headers={"X-Entry-Required": "1"}) from e  # 前端据此回到人脸页


# 鉴权与业务共用一次事务：查询读同一快照，写操作持锁校验到提交为止。
def read_user_id(request: Request, db: Session = Depends(get_read_db)) -> int:
    return current_user_id(request, db)


def require_read_entry(x_entry_token: str = Header(default=""), db: Session = Depends(get_read_db),
                       user_id: int = Depends(read_user_id)) -> None:
    require_entry(x_entry_token, db, user_id)


def _demo_only() -> None:
    if not get_settings().demo_mode:
        raise HTTPException(404)


public = APIRouter(prefix="/api")  # 不需要进入凭证：健康检查、进入前人脸核身本身
entry_api = APIRouter(prefix="/api", dependencies=[Depends(require_entry)])
api = APIRouter(prefix="/api", dependencies=[Depends(wait_for_calendar), Depends(require_entry)])
read_api = APIRouter(prefix="/api", dependencies=[Depends(wait_for_calendar), Depends(require_read_entry)])
admin = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])
dev = APIRouter(prefix="/dev", dependencies=[Depends(_demo_only), Depends(require_admin)])


class ChatIn(BaseModel):
    session_id: str | None = None
    text: str = Field(default="", max_length=500)
    selection: dict | None = None


@api.post("/chat")
def chat(body: ChatIn, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    if not body.text.strip() and not body.selection:
        raise HTTPException(400, "消息不能为空")
    # 别人的会话或记录按不存在处理：记拒绝审计；别人的会话改用新会话，选择里别人的编号换成不存在的编号，
    # 响应和猜了一个不存在的编号完全一样
    foreign_session, selection = ownership.foreign_chat_refs(db, user_id, body.session_id, body.selection)
    session_id = None if foreign_session else body.session_id
    r = handle_turn(db, user_id=user_id, session_id=session_id, text=body.text, selection=selection)
    return {"session_id": r.session_id, "trace_id": r.trace_id, **({"hide_user_text": True} if r.hide_user_text else {}),
            "reply": {"text": r.text, "source": r.source,
            "ai_generated": r.ai_generated, "workflow": r.workflow, "elapsed_ms": r.elapsed_ms}, "cards": r.cards}


def _outcome(fn, db: Session, **kwargs):
    try:
        out = fn(db, **kwargs)
    except actions.ActionError as e:
        db.commit()  # 拒绝事件也要落审计
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return {"status": out.status, "card": out.card, "message": out.message,
            **({"extra_cards": out.extra_cards} if out.extra_cards else {})}


class ConfirmIn(BaseModel):
    digest: str


@api.post("/actions/{action_id}/confirm")
def confirm(action_id: str, body: ConfirmIn, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    return _outcome(actions.confirm, db, action_id=action_id, digest=body.digest, user_id=user_id)


@api.post("/actions/{action_id}/cancel")
def cancel(action_id: str, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    return _outcome(actions.cancel, db, action_id=action_id, user_id=user_id)


class VerifyIn(BaseModel):
    factor: Literal["face", "sms", "pay_password"]
    value: SecretStr = Field(max_length=200)


@api.post("/auth/challenges/{challenge_id}/verify")
def verify(challenge_id: str, body: VerifyIn, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    return _outcome(actions.verify_factor, db, challenge_id=challenge_id, factor=body.factor,
                    value=body.value.get_secret_value(),
                    user_id=user_id)


@read_api.get("/accounts")
def accounts(db: Session = Depends(get_read_db), user_id: int = Depends(read_user_id)):
    rows = db.scalars(select(Account).where(Account.user_id == user_id)).all()
    return [{"id": a.id, "name": a.name, "tail": a.card_tail, "balance": fmt_yuan(a.balance_fen)} for a in rows]


@api.get("/welcome")
def welcome(db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    data = get_welcome(db, user_id)
    if data is None:
        raise HTTPException(404, "用户不存在")
    return data


@api.get("/pots/{pot_id}/txns")
def pot_transactions(pot_id: str, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    try:
        return pot_txns(db, user_id, pot_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@api.get("/wealth/products")
def wealth_products(db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """理财产品列表（只读）：给对比页「添加产品」弹层用，筛选在前端做；适当性 fit 由后端判断。"""
    with db:
        products = all_products(db)
        profile = latest_profile(db, user_id)
    return product_list(products, profile)


@api.get("/transfers/{action_id}")
def original_transfer(action_id: str, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    ownership.require_request_record(db, PendingAction, action_id, user_id)
    try:
        return transfer_receipt(db, user_id, action_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@read_api.get("/wealth/products/{code}")
def wealth_product(code: str, db: Session = Depends(get_read_db), user_id: int = Depends(read_user_id)):
    """理财产品详情（只读）。申购不在这里：详情页的「申购」按钮走 /chat 的 selection，和对话里说「买」是同一条路。"""
    detail = product_detail(db, user_id, code[:8])
    if detail is None:
        raise HTTPException(404, "没有这款产品")
    return detail


@api.get("/wealth/compare")
def wealth_compare(codes: str = Query(default=""), db: Session = Depends(get_db),
                  user_id: int = Depends(current_user_id)):
    """理财产品对比数据（只读，REQ-0004）：2–4 个代码按传入顺序返回，与对话对比卡同源，另带每日净值序列。
    参数不对整单 400，不返回部分数据；不写库、不建待确认动作。"""
    requested = [code.strip().upper() for code in codes.split(",")]
    if not 2 <= len(requested) <= 4:
        raise HTTPException(400, "请提供 2 到 4 个产品代码")
    if not all(requested):
        raise HTTPException(400, "产品代码不能为空")
    if len(set(requested)) != len(requested):
        raise HTTPException(400, "产品代码不能重复")
    # 产品和测评取自同一个事务。退出时释放读数据占用的写锁，再计算净值。
    with db:
        products = db.scalars(select(WealthProduct).where(WealthProduct.code.in_(requested)))
        by_code = {p.code: p for p in products}
        if len(by_code) != len(requested):
            raise HTTPException(400, "有产品代码不存在，请核对后重新对比")
        profile = latest_profile(db, user_id)
    return scrub(compare_data([by_code[code] for code in requested], profile))


def _card_call(fn, db: Session, *args):
    try:
        out = fn(db, *args)
    except actions.ActionError as e:
        db.commit()  # 人脸失败也要落审计和熔断计数
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return out


@api.get("/cards/{card_id}")
def card_detail(card_id: int, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """卡片列表上点开一张卡的详情（只读）。卡号只给掩码，完整卡号走下面的人脸验证。"""
    return _card_call(card_tools.card_detail, db, user_id, card_id)


@entry_api.post("/cards/{card_id}/reveal")
def card_reveal_start(card_id: int, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """详情里点小眼睛：发一个模拟人脸挑战（只要人脸，不要短信）。"""
    return _card_call(card_tools.start_reveal, db, user_id, card_id)


class RevealIn(BaseModel):
    factor: Literal["face"]
    value: str = Field(max_length=200)


@entry_api.post("/cards/reveals/{challenge_id}/verify")
def card_reveal_verify(challenge_id: str, body: RevealIn, db: Session = Depends(get_db),
                       user_id: int = Depends(current_user_id)):
    """人脸通过后返回一次完整卡号（只在这个响应里出现，不进审计、不进对话和模型上下文）。"""
    return _card_call(card_tools.reveal_number, db, user_id, challenge_id[:32], body.value)


@read_api.get("/bill/txns")
def bill_txns(start: datetime, end: datetime, kind: str | None = None, category: str | None = None,
              keyword: str | None = Query(default=None, max_length=100), min_amount: str | None = Query(default=None, max_length=20),
              max_amount: str | None = Query(default=None, max_length=20), offset: int = Query(default=0, ge=0),
              limit: int = Query(default=100, ge=1, le=200),
              db: Session = Depends(get_read_db), user_id: int = Depends(read_user_id)):
    """消费分类卡 / 交易明细卡点开后的完整明细（只读）。参数照抄卡片上的 detail，口径和对话里查到的一致。"""
    start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)  # 卡片给的是不带时区的北京时间
    if end <= start or end - start > timedelta(days=DETAIL_MAX_DAYS):
        raise HTTPException(400, f"时间范围不对：结束要晚于开始，最长 {DETAIL_MAX_DAYS} 天")
    return txn_detail(db, user_id, start, end, kind=kind, category=category, keyword=keyword,
                      min_amount=min_amount, max_amount=max_amount, offset=offset, limit=limit)


@entry_api.get("/handoff/{code}")
def handoff(code: str, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """企业微信引导链接里的转交码 → 用户在企业微信里说的那句话，App 填进输入框（不自动发送）。"""
    text = take_handoff(db, code[:16], user_id)
    if text is None:
        ownership.record_denied(db, user_id, ImHandoff, code[:16])  # 过期、不存在或别人的转交码都记一条拒绝
        db.commit()
        raise HTTPException(404, "链接已过期，请在这里重新说一下要办理什么")
    return {"text": text}


@public.get("/health")
def health():
    s = get_settings()
    return {"ok": True, "llm": {"ready": s.llm_ready, "provider": s.llm_provider, "model": s.llm_model,
                                "base_url": s.llm_base_url},
            "demo_mode": s.demo_mode, "admin_protected": bool(s.admin_password),
            "entry_face_required": s.entry_face_required}


class EntryFaceIn(BaseModel):
    value: str = Field(max_length=200)  # 模拟活体检测的断言


@public.post("/auth/entry-face")
def entry_face(body: EntryFaceIn, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """进入前人脸核身（模拟）：通过后签发进入凭证，App 之后的 /api 请求都带上（X-Entry-Token）。"""
    try:
        out = entry.verify_face(db, user_id=user_id, value=body.value)
    except entry.EntryError as e:
        db.commit()  # 失败事件也要落审计
        raise HTTPException(400, str(e)) from e
    db.commit()
    return out


# ---------- 运营后台 ----------

class LLMConfigIn(BaseModel):
    provider: Literal["deepseek", "glm"]
    api_key: str = Field(default="", max_length=200)  # 留空 = 沿用已有密钥，只切换供应商
    enabled: bool | None = None
    workflow: bool | None = None
    admin_password: str = Field(default="", max_length=64)


@admin.get("/llm-config")
def llm_config():
    return llm_setup.status()


@admin.post("/llm-config")
def llm_config_save(body: LLMConfigIn, db: Session = Depends(get_db)):
    try:
        out = llm_setup.save(body.provider, body.api_key, body.enabled, body.admin_password, body.workflow)
    except llm_setup.ConfigError as e:
        raise HTTPException(400, str(e)) from e
    # 审计只记改了什么，不记密钥和口令本身
    audit.record(db, "admin", "llm_config", {"provider": body.provider, "key_updated": bool(body.api_key.strip()),
                                             "enabled": body.enabled, "workflow": body.workflow,
                                             "admin_password_set": bool(body.admin_password)})
    db.commit()
    return out


@admin.post("/llm-config/test")
def llm_config_test():
    return llm_setup.test_connection()


class WecomConfigIn(BaseModel):
    bot_id: str = Field(default="", max_length=128)  # 留空 = 沿用已填写的
    secret: str = Field(default="", max_length=200)
    app_h5_url: str = Field(default="", max_length=200)
    disable: bool = False


def _audit_wecom_config(body: WecomConfigIn) -> None:
    with new_session() as db:  # 审计只记改了什么，不记 Secret
        audit.record(db, "admin", "wecom_config", {"disable": body.disable, "bot_id_updated": bool(body.bot_id.strip()),
                                                   "secret_updated": bool(body.secret.strip()),
                                                   "app_h5_url": body.app_h5_url.strip()})
        db.commit()


@admin.get("/wecom-config")
def wecom_config():
    return wecom_setup.status()


@admin.post("/wecom-config", dependencies=[Depends(admit_write)])
async def wecom_config_save(body: WecomConfigIn):
    """保存后当场按新配置重连（长连接任务在事件循环里，所以这个接口是 async）。"""
    try:
        wecom_setup.save(body.bot_id, body.secret, body.app_h5_url, body.disable)
    except llm_setup.ConfigError as e:
        raise HTTPException(400, str(e)) from e
    wecom.restart(get_settings())
    await run_in_threadpool(_audit_wecom_config, body)
    return wecom_setup.status()


class EmbeddingConfigIn(BaseModel):
    provider: str = Field(default="", max_length=32)
    api_key: str = Field(default="", max_length=200)  # 留空 = 沿用已有密钥
    model: str = Field(default="", max_length=100)  # 留空 = 用供应商预设
    base_url: str = Field(default="", max_length=200)
    disable: bool = False  # 停用向量检索，只用 BM25（密钥保留）


@admin.get("/embedding-config")
def embedding_config():
    return embedding_setup.status()


@admin.post("/embedding-config")
def embedding_config_save(body: EmbeddingConfigIn, db: Session = Depends(get_db)):
    try:
        out = embedding_setup.save(body.provider, body.api_key, body.model, body.base_url, body.disable)
    except llm_setup.ConfigError as e:
        raise HTTPException(400, str(e)) from e
    # 审计只记改了什么，不记密钥
    audit.record(db, "admin", "embedding_config", {"provider": "" if body.disable else body.provider.strip().lower(),
                                                   "disable": body.disable, "key_updated": bool(body.api_key.strip()),
                                                   "model": body.model.strip(), "base_url": body.base_url.strip()})
    db.commit()
    return out


@admin.post("/embedding-config/test")
def embedding_config_test():
    return embedding_setup.test_connection()


@admin.get("/rerank-config")
def rerank_config():
    return rerank_setup.status()


@admin.post("/rerank-config")
def rerank_config_save(body: EmbeddingConfigIn, db: Session = Depends(get_db)):
    """字段和向量设置一样：provider / api_key / model / base_url / disable（停用 = 不重排，密钥保留）。"""
    try:
        out = rerank_setup.save(body.provider, body.api_key, body.model, body.base_url, body.disable)
    except llm_setup.ConfigError as e:
        raise HTTPException(400, str(e)) from e
    # 审计只记改了什么，不记密钥
    audit.record(db, "admin", "rerank_config", {"provider": "" if body.disable else body.provider.strip().lower(),
                                                "disable": body.disable, "key_updated": bool(body.api_key.strip()),
                                                "model": body.model.strip(), "base_url": body.base_url.strip()})
    db.commit()
    return out


@admin.post("/rerank-config/test")
def rerank_config_test():
    return rerank_setup.test_connection()


class AgenticIn(BaseModel):
    enabled: bool


@admin.get("/agentic-config")
def agentic_config():
    return agentic_setup.status()


@admin.post("/agentic-config")
def agentic_config_save(body: AgenticIn, db: Session = Depends(get_db)):
    """知识库 agentic 重查开关（没查到时让对话模型改写问题再查一次）。"""
    out = agentic_setup.save(body.enabled)
    audit.record(db, "admin", "kb_agentic_config", {"enabled": body.enabled})
    db.commit()
    return out


@admin.get("/audit")
def audit_list(trace_id: str | None = None, limit: int = 100, db: Session = Depends(get_read_db)):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500))
    if trace_id:
        q = select(AuditLog).where(AuditLog.trace_id == trace_id).order_by(AuditLog.id)
    return [{"id": x.id, "trace_id": x.trace_id, "session_id": x.session_id, "event": x.event_type,
             "payload": x.payload, "hash": x.hash[:16], "at": x.created_at.isoformat()} for x in db.scalars(q)]


@admin.post("/audit/verify")
def audit_verify(db: Session = Depends(get_read_db)):
    return audit.verify(db)


@admin.get("/ledger/check", dependencies=[Depends(wait_for_calendar)])
def ledger_check(db: Session = Depends(get_read_db), user_id: int = Depends(read_user_id)):
    accts = db.scalars(select(Account).where(Account.user_id == user_id)).all()
    return {"balanced": is_balanced(db),
            "accounts": [{"id": a.id, "balance_fen": a.balance_fen, "ledger_fen": ledger_balance(db, a.id)} for a in accts]}


class KillSwitchIn(BaseModel):
    enabled: bool
    reason: str = ""


@admin.post("/kill-switch")
def kill_switch(body: KillSwitchIn, db: Session = Depends(get_db)):
    set_flag(db, "kill_switch", {"enabled": body.enabled, "reason": body.reason})
    audit.record(db, "admin", "kill_switch", {"enabled": body.enabled, "reason": body.reason})
    db.commit()
    return {"enabled": kill_switch_on(db)}


@admin.get("/actions")
def action_list(db: Session = Depends(get_read_db)):
    rows = db.scalars(select(PendingAction).order_by(PendingAction.created_at.desc()).limit(50)).all()
    return [{"id": a.id, "level": a.level, "status": a.status, "display": a.display, "reasons": a.reasons,
             "trace_id": a.trace_id, "created_at": a.created_at.isoformat()} for a in rows]


# 按 trace 回放：一轮对话从用户消息到执行结果的全部审计事件都带同一个 trace_id（确认、验证沿用出卡时的 trace）
_OUTCOME_EVENTS = {"execution": None, "execution_failed": "failed", "action_cancelled": "cancelled",
                   "action_expired": "expired", "action_invalidated": "invalidated", "breaker_blocked": "blocked",
                   "auth_challenge": "awaiting_auth", "action_created": "pending",
                   "entry_face_passed": "verified", "entry_face_failed": "auth_failed"}
_ENTRY_EVENTS = {"entry_face_passed", "entry_face_failed"}


def _trace_summary(trace_id: str, events: list[AuditLog]) -> dict:
    first = next((e for e in events if e.event_type == "user_message"), None)
    first_event = events[0].event_type
    level, outcome, flags = None, "replied", []
    for e in events:
        p = e.payload
        if e.event_type in ("action_created", "policy_decision") and p.get("level"):
            level = p["level"]
        if e.event_type == "policy_decision" and p.get("block"):
            outcome = "blocked"
        if e.event_type in _OUTCOME_EVENTS:
            outcome = _OUTCOME_EVENTS[e.event_type] or p.get("status", "succeeded")
        if e.event_type == "injection_suspected":
            flags = p.get("flags", [])
    if first is not None:
        text = first.payload.get("text")
    elif first_event in _ENTRY_EVENTS:
        text = "进入前人脸核身"
    elif first_event == "confidentiality_blocked":
        text, outcome = "内部提示索取已拒绝", "blocked"
    else:
        text = None
    return {"trace_id": trace_id, "session_id": events[0].session_id, "text": text,
            "started_at": events[0].created_at.isoformat(), "ended_at": events[-1].created_at.isoformat(),
            "events": len(events), "level": level, "outcome": outcome, "flags": flags,
            "breaker": any(e.event_type in ("breaker_tripped", "breaker_blocked") for e in events)}


@admin.get("/traces")
def trace_list(limit: int = 20, db: Session = Depends(get_read_db)):
    """最近的对话轮次（不含运营操作），每条带用户原话、风险等级和最终结果，供运营后台选择回放。"""
    rows = db.execute(select(AuditLog.trace_id).where(AuditLog.trace_id.not_in(("admin", "system")))
                      .group_by(AuditLog.trace_id).order_by(func.max(AuditLog.id).desc()).limit(min(limit, 100))).all()
    out = []
    for (trace_id,) in rows:
        events = db.scalars(select(AuditLog).where(AuditLog.trace_id == trace_id).order_by(AuditLog.id)).all()
        out.append(_trace_summary(trace_id, list(events)))
    return out


# ---------- 熔断（技术文档 §5.7） ----------

@admin.get("/risk-events")
def risk_events(limit: int = 50, db: Session = Depends(get_read_db)):
    """熔断处置记录、最近的安全事件、工具断路器状态和当前阈值。"""
    return breaker.overview(db, min(limit, 200))


class ReleaseIn(BaseModel):
    operator: str = Field(default="运营后台", max_length=32)
    note: str = Field(default="", max_length=200)


def _breaker_op(fn, db: Session, *args, **kwargs):
    try:
        out = fn(db, *args, **kwargs)
    except breaker.BreakerError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return out


@admin.post("/breaker/trips/{trip_id}/release")
def breaker_release(trip_id: str, body: ReleaseIn, db: Session = Depends(get_db)):
    return breaker.trip_view(_breaker_op(breaker.release, db, trip_id, operator=body.operator, note=body.note))


@admin.post("/breaker/circuits/{tool}/reset")
def circuit_reset(tool: str, body: ReleaseIn, db: Session = Depends(get_db)):
    _breaker_op(breaker.reset_circuit, db, tool, operator=body.operator)
    return {"tool": tool, "state": "closed"}


# 用户侧：熔断提示卡上「联系人工客服」，模拟客服核实后解除（security/support.py）。只能处理自己的熔断

@entry_api.get("/breaker/trips/{trip_id}/support")
def breaker_support(trip_id: str, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    return _breaker_op(support.script, db, trip_id, user_id=user_id)


class SupportReviewIn(BaseModel):
    self_operated: bool
    identity: str = Field(default="", max_length=64)


@entry_api.post("/breaker/trips/{trip_id}/support")
def breaker_support_review(trip_id: str, body: SupportReviewIn, db: Session = Depends(get_db),
                           user_id: int = Depends(current_user_id)):
    return _breaker_op(support.review, db, trip_id, user_id=user_id, self_operated=body.self_operated,
                       identity=body.identity)


# ---------- 开发接口（仅演示模式） ----------

@dev.post("/payment-agreement/reset")
def reset_payment_agreement(db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """演示协议流程时撤回当前用户的协议和免密授权，不重建银行账本。"""
    row = payments.consent(db, user_id)
    row.agreement_version, row.agreement_signed_at = None, None
    row.agreement_revoked_at, row.mandate_offer_dismissed_at = clock.now(), None
    for mandate in db.scalars(select(PaymentMandate).where(PaymentMandate.user_id == user_id,
                                                         PaymentMandate.status == "active")):
        mandate.status, mandate.revoked_at = "revoked", clock.now()
    db.commit()
    return {"ok": True}


@dev.post("/seed")
def reset_seed(request: Request, db: Session = Depends(get_db)):
    calendar = request.app.state.calendar
    with calendar.changing():
        # DDL、索引和种子数据共用一个写事务，WAL 读者在提交前一直看到完整的旧库。
        conn = db.connection()
        Base.metadata.drop_all(conn)
        Base.metadata.create_all(conn)
        with clock.resetting():
            today = clock.now().date()
            seed(db)
        calendar.checked_day = today
    return {"ok": True}


class TravelIn(BaseModel):
    days: int = 0
    hours: int = 0


@dev.post("/time-travel")
def time_travel(body: TravelIn, request: Request, db: Session = Depends(get_db)):
    calendar = request.app.state.calendar
    with calendar.changing():
        at = calendar.advance_locked(db, timedelta(days=body.days, hours=body.hours))
    return {"now": at.isoformat()}


@dev.post("/aa/shares/{share_id}/pay", dependencies=[Depends(wait_for_calendar)])
def aa_share_pay(share_id: int, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """模拟 AA 参与人付款（对方银行入账），收款状态从「已发送」变为「已付清」。"""
    from ..tools.transfer import aa_mark_paid  # 转账补全（WS1）

    try:
        card = aa_mark_paid(db, user_id=user_id, share_id=share_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return {"card": card}


# ---------- 跨场景联动（WS7）：计划同步、时间快进触发临期任务 ----------

class PlanSyncIn(BaseModel):
    session_id: str | None = None


@api.post("/plans/sync")
def plan_sync(body: PlanSyncIn, db: Session = Depends(get_db), user_id: int = Depends(current_user_id)):
    """确认卡办完后前端调一次：计划里的步骤跟着推进（出下一张确认卡）。没有进行中的计划时返回空。"""
    from ..agent import planner
    from ..models import ChatSession
    from ..scenes.calendar import plan_reminders

    out = planner.sync_session(db, user_id=user_id, session_id=body.session_id)
    # 重置后传来的旧会话沿用空结果，不消耗新会话的提醒。
    if body.session_id is None or db.get(ChatSession, body.session_id) is not None:
        out["reminders"] = plan_reminders(db, user_id)
    else:
        out["reminders"] = []
    db.commit()
    return out


class FastForwardIn(BaseModel):
    days: int = 0
    hours: int = 0
    to: str | None = None  # 直接快进到某个时间（ISO，北京时间），如计划卡上的临期时间


@dev.post("/fast-forward")
def fast_forward(body: FastForwardIn, request: Request, db: Session = Depends(get_db)):
    """时间快进 + 定时扫描：到期的定时转账、心愿罐、到了临期时间的计划立即执行，返回要推送给用户的消息。"""
    from ..agent import planner
    from ..scenes.api import tick as scene_tick
    from ..scenes.calendar import plan_reminders

    calendar = request.app.state.calendar
    with calendar.changing():
        user_id = current_user_id(request, db)
        target = None
        delta = timedelta(days=body.days, hours=body.hours)
        if body.to:
            try:
                target = datetime.fromisoformat(body.to).replace(tzinfo=None, microsecond=0)
            except ValueError as e:
                raise HTTPException(400, "时间格式不对") from e
        at = calendar.advance_locked(db, delta, target)
    events = planner.tick(db, user_id=user_id)
    events.extend(scene_tick(db, user_id))
    reminders = plan_reminders(db, user_id)
    db.commit()
    return {"now": at.isoformat(), "events": events, "reminders": reminders}


# ---------- 账号（REQ-0011） ----------


class SmsIn(BaseModel):
    phone: str

    @model_validator(mode="before")
    @classmethod
    def validate_phone(cls, data):
        phone = data.get("phone") if isinstance(data, dict) else None
        if not isinstance(phone, str) or not login.PHONE.fullmatch(phone):
            raise HTTPException(400, "手机号格式不正确")
        return data


class LoginIn(BaseModel):
    phone: str
    code: str

    @field_validator("phone", "code", mode="before")
    @classmethod
    def login_text(cls, value):
        # 格式错误的值也走登录失败流程，错误验证码同样计入尝试次数。
        return value if isinstance(value, str) else ""


def _account_view(user: User) -> dict:
    return {"id": user.id, "display_name": user.name, "phone_tail": user.phone_tail}


@public.post("/auth/sms")
def account_sms(body: SmsIn, db: Session = Depends(get_db)):
    return login.send_sms(db, body.phone)


@public.post("/auth/login")
def account_login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    user, created = login.authenticate(db, body.phone, body.code)
    session.issue(response, user.id, user.session_ver)
    return {"user": _account_view(user), "created": created}


@public.post("/auth/logout")
def account_logout(request: Request, response: Response, db: Session = Depends(get_db)):
    claims = session.read(request)
    if claims:
        user = db.get(User, claims["uid"])
        if user is not None and user.session_ver == claims.get("ver"):
            user.session_ver = new_session_ver(user.session_ver)
            db.commit()
    session.clear(response)
    return {"ok": True}


@public.get("/me")
def account_me(db: Session = Depends(get_read_db), user_id: int = Depends(read_user_id)):
    return {"user": _account_view(db.get(User, user_id)), "auth_mode": get_settings().auth_mode}


@public.post("/me/reset")
def account_reset(request: Request, db: Session = Depends(get_db)):
    login.reset(db, lambda session_db: current_user_id(request, session_db))
    return {"ok": True}
