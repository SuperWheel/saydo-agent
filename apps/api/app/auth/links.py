"""IM 一次性链接。调用方提交事务，让链接消费和绑定等业务修改一起生效。"""

import hashlib
import secrets
import threading
import time
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .. import clock, netinfo
from ..config import get_settings
from ..models import OneTimeLink

TTL_S = 600

# 已经发给用户、但后台任务还没写进数据库的令牌（公众号「查看结果」卡片）。打开时显示「生成中」，而不是「无效」。
# 和公众号去重表一样在进程内存里，部署必须单 worker。
_reserved: dict[str, float] = {}
_reserved_lock = threading.Lock()


def reserve(token: str) -> None:
    with _reserved_lock:
        now = time.monotonic()
        for t in [t for t, exp in _reserved.items() if exp < now]:
            del _reserved[t]
        _reserved[token] = now + TTL_S


def release(token: str) -> None:
    with _reserved_lock:
        _reserved.pop(token, None)


def reserved(token: str) -> bool:
    with _reserved_lock:
        exp = _reserved.get(token)
    return exp is not None and exp >= time.monotonic()


class LinkGone(Exception):
    """链接无效、过期、已用或用途不符。"""


class LinkPending(Exception):
    """完整回复尚未生成，稍后可以再次打开。"""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(16)


def issue(db: Session, *, purpose: str, channel: str, external_id: str | None = None,
          user_id: int | None = None, payload: dict | None = None, token: str | None = None) -> str:
    """token 可以事先在内存里生成（公众号的「查看结果」卡片要在不碰数据库的情况下先拿到地址）。"""
    token = token or new_token()
    db.add(OneTimeLink(token_hash=_digest(token), purpose=purpose, channel=channel, external_id=external_id,
                       user_id=user_id, payload=payload, expires_at=clock.now() + timedelta(seconds=TTL_S)))
    db.flush()
    return token


def _insert_once(db: Session):
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    return insert(OneTimeLink.__table__).on_conflict_do_nothing(index_elements=["token_hash"])


def issue_reserved(db: Session, token: str, purpose: str, channel: str, external_id: str, user_id: int | None) -> bool:
    """后台签发预留令牌；停服事务可能已经为同一个令牌写好了重启提示。"""
    result = db.execute(_insert_once(db).values(token_hash=_digest(token), purpose=purpose, channel=channel,
                        external_id=external_id, user_id=user_id, expires_at=clock.now() + timedelta(seconds=TTL_S)))
    return result.rowcount == 1


def interrupt_results(db: Session, channel: str, tokens: list[str], text: str) -> None:
    """在一个事务里处理已发卡但尚未建行的令牌，以及已签发、仍待回填的结果链接。"""
    now = clock.now()
    with _reserved_lock:
        stamp = time.monotonic()
        reserved = [(token, _reserved[token] - stamp) for token in tokens if _reserved.get(token, 0) > stamp]
    if reserved:
        # 尚未开始处理的消息只写通用提示，不写账号数据，沿用卡片原有的到期时间。
        db.execute(_insert_once(db), [
            {"token_hash": _digest(token), "purpose": "result", "channel": channel, "payload": {"text": text},
             "expires_at": now + timedelta(seconds=left)} for token, left in reserved])
    db.execute(update(OneTimeLink).where(
        OneTimeLink.channel == channel, OneTimeLink.purpose == "result", OneTimeLink.used_at.is_(None),
        OneTimeLink.expires_at > now, OneTimeLink.payload.is_(None)).values(payload={"text": text}))


def site_url(path: str) -> str:
    """网页的公开地址加上路径；本机演示时 127.0.0.1 换成局域网地址，手机才打得开。"""
    return netinfo.phone_url(get_settings().app_h5_url.rstrip("/")) + path


def url(token: str) -> str:
    return site_url("/l/" + token)


def find(db: Session, token: str) -> OneTimeLink | None:
    if not token or len(token) > 64:
        return None
    return db.scalar(select(OneTimeLink).where(OneTimeLink.token_hash == _digest(token))
                     .execution_options(populate_existing=True))


def status(link: OneTimeLink | None) -> str:
    if link is None:
        return "invalid"
    if link.used_at is not None:
        return "used"
    if link.expires_at <= clock.now():
        return "expired"
    if link.purpose == "result" and link.payload is None:
        return "pending"
    return "ok"


def consume(db: Session, token: str, purpose: str) -> OneTimeLink:
    """条件更新确保并发打开同一条链接时只有一个请求能成功。"""
    link = find(db, token)
    if link is None or link.purpose != purpose:
        raise LinkGone
    state = status(link)
    if state == "pending":
        raise LinkPending
    if state != "ok":
        raise LinkGone
    now = clock.now()
    consumed = db.execute(update(OneTimeLink).where(OneTimeLink.id == link.id, OneTimeLink.used_at.is_(None),
                                                    OneTimeLink.expires_at > now).values(used_at=now))
    if consumed.rowcount != 1:
        raise LinkGone
    return link


def revoke_for(db: Session, channel: str, external_id: str) -> int:
    """IM 账号改绑后，作废它名下还没用掉的办理、结果链接：这些链接属于旧账号，不能再打开。"""
    done = db.execute(update(OneTimeLink).where(
        OneTimeLink.channel == channel, OneTimeLink.external_id == external_id,
        OneTimeLink.purpose.in_(("handoff", "result")), OneTimeLink.used_at.is_(None)).values(used_at=clock.now()))
    return done.rowcount


def fill_result(db: Session, token: str, text: str) -> None:
    """完整回复和停服提示以先写入者为准，重复提交不会改变已发布的结果。"""
    updated = db.execute(update(OneTimeLink).where(
        OneTimeLink.token_hash == _digest(token), OneTimeLink.purpose == "result",
        OneTimeLink.payload.is_(None)).values(payload={"text": text}))
    if not updated.rowcount:
        link = find(db, token)
        if link is None or link.purpose != "result":
            raise LinkGone
