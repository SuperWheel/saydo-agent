"""IM 一次性链接。调用方提交事务，让链接消费和绑定等业务修改一起生效。"""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import clock, netinfo
from ..config import get_settings
from ..models import OneTimeLink

TTL_S = 600


class LinkGone(Exception):
    """链接无效、过期、已用或用途不符。"""


class LinkPending(Exception):
    """完整回复尚未生成，稍后可以再次打开。"""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(db: Session, *, purpose: str, channel: str, external_id: str | None = None,
          user_id: int | None = None, payload: dict | None = None) -> str:
    token = secrets.token_urlsafe(16)
    db.add(OneTimeLink(token_hash=_digest(token), purpose=purpose, channel=channel, external_id=external_id,
                       user_id=user_id, payload=payload, expires_at=clock.now() + timedelta(seconds=TTL_S)))
    db.flush()
    return token


def url(token: str) -> str:
    return netinfo.phone_url(get_settings().app_h5_url.rstrip("/")) + "/l/" + token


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


def fill_result(db: Session, token: str, text: str) -> None:
    """后台生成完整回复后填入结果，使用时间由打开链接的请求写入。"""
    link = find(db, token)
    if link is None or link.purpose != "result":
        raise LinkGone
    link.payload = {"text": text}
    db.flush()
