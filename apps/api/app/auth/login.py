"""手机号登录。验证码按真实时间生效，账号、种子数据和登录审计在同一事务中提交。"""

import hmac
import re
import secrets
from collections.abc import Callable
from time import time

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..core_mock import seed
from ..db import new_read_session
from ..models import SmsLogin, User

PHONE = re.compile(r"1[3-9][0-9]{9}")
CODE = re.compile(r"[0-9]{6}")
TTL_S = 300
RESEND_S = 30
MAX_ATTEMPTS = 5


def _digest(purpose: str, value: str) -> str:
    key = f"{purpose}|{get_settings().app_secret}".encode()
    return hmac.digest(key, value.encode(), "sha256").hex()


def send_sms(db: Session, phone: str) -> dict:
    phone_hash = _digest("login-phone", phone)
    sms = db.get(SmsLogin, phone_hash)
    now = time()
    if sms is not None and now - sms.sent_at < RESEND_S:
        raise HTTPException(429, "验证码发送过于频繁")

    code = f"{secrets.randbelow(1_000_000):06d}"
    if sms is None:
        sms = SmsLogin(phone_hash=phone_hash)
        db.add(sms)
    sms.code_hash = _digest("login-code", f"{phone_hash}|{code}")
    sms.sent_at = now
    sms.attempts = 0
    db.commit()
    return {"sent": True, "ttl_s": TTL_S, "demo_code": code if get_settings().demo_mode else None}


def authenticate(db: Session, phone: str, code: str) -> tuple[User, bool]:
    trace_id = secrets.token_hex(8)
    valid_phone = PHONE.fullmatch(phone) is not None
    phone_hash = _digest("login-phone", phone) if valid_phone else None
    evidence = {"phone_tail": phone[-4:]} if valid_phone else {}
    prepared = None
    while True:
        sms = db.get(SmsLogin, phone_hash) if valid_phone else None
        if sms is None or time() >= sms.sent_at + TTL_S or sms.attempts >= MAX_ATTEMPTS:
            accepted = False
        else:
            accepted = bool(CODE.fullmatch(code)) and hmac.compare_digest(
                _digest("login-code", f"{phone_hash}|{code}"), sms.code_hash)
            if not accepted:
                sms.attempts += 1
        if not accepted:
            audit.record(db, trace_id, "login_failed", evidence)
            db.commit()
            raise HTTPException(401, "验证码错误或已过期")

        user = db.scalar(select(User).where(User.phone_hash == phone_hash))
        if user is not None:
            break
        count = db.scalar(select(func.count(User.id)).where(User.phone_hash.is_not(None)))
        if count >= get_settings().max_demo_users:
            audit.record(db, trace_id, "login_failed", {**evidence, "reason": "体验名额已满"})
            db.commit()
            raise HTTPException(403, "体验名额已满")
        if prepared is not None and seed.seed_is_current(db, prepared):
            break
        # 这轮只校验了验证码和名额。释放写锁，生成完后重新核对，防止并发消费验证码或占满名额。
        db.rollback()
        prepared = seed.prepare_user_seed(db)

    created = user is None
    if created:
        tail = phone[-4:]
        user = User(name=f"用户 {tail}", phone_masked=f"{phone[:3]}****{tail}", phone_hash=phone_hash,
                    phone_tail=tail)
        db.add(user)
        db.flush()
        seed.seed_user(db, user.id, prepared)
        audit.record(db, trace_id, "account_created", {**evidence, "user_id": user.id})

    # 一码一用：作废这条验证码但保留发送时间，30 秒重发限制照常生效
    sms.code_hash, sms.attempts = "", MAX_ATTEMPTS
    audit.record(db, trace_id, "login_succeeded", {**evidence, "user_id": user.id})
    db.commit()
    return user, created


def reset(db: Session, resolve_user_id: Callable[[Session], int]) -> None:
    while True:
        # 已撤销的会话直接返回；生成种子前就结束读事务。
        with new_read_session() as reader:
            resolve_user_id(reader)
        prepared = seed.prepare_user_seed(db)
        # 在写事务内复用当前用户校验，退出登录和重置按写锁顺序生效。
        user_id = resolve_user_id(db)
        user = db.get(User, user_id)
        if seed.seed_is_current(db, prepared):
            break
        db.rollback()
    seed.reset_user(db, user_id, prepared)
    user.entry_ver += 1
    audit.record(db, secrets.token_hex(8), "account_reset", {"user_id": user_id})
    db.commit()
