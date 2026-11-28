"""IM 一次性链接的落地接口。微信预取页面时只查看状态，用户提交后才消耗链接。"""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from . import current_user_id
from .. import audit
from ..auth import links, session
from ..channels import bind
from ..config import get_settings
from ..db import get_db
from ..models import ImBinding, User

router = APIRouter(prefix="/api")
GONE = "链接已失效，请回到公众号重新获取"


@router.get("/link/{token}")
def inspect_link(token: str, request: Request, db: Session = Depends(get_db)):
    link = links.find(db, token)
    purpose = link.purpose if link else None
    needs_login = (purpose == "bind" and getattr(get_settings(), "auth_mode", "demo") == "session"
                   and session.read(request) is None)
    return {"purpose": purpose, "status": links.status(link), "needs_login": needs_login}


@router.post("/link/{token}/bind")
def bind_link(token: str, user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    try:
        link = links.consume(db, token, "bind")
    except links.LinkGone as e:
        raise HTTPException(410, GONE) from e
    user = db.get(User, user_id)
    if not link.external_id or user is None:
        raise HTTPException(410, GONE)
    binding = bind(db, link.channel, link.external_id, auto_bind=False)
    rebound = binding is not None and binding.user_id != user_id
    if binding is None:
        db.add(ImBinding(channel=link.channel, external_id=link.external_id, user_id=user_id))
    elif rebound:
        binding.user_id = user_id
        binding.session_id = None
    audit.record(db, secrets.token_hex(8), "im_bound", {"channel": link.channel, "user_id": user_id, "rebound": rebound})
    db.commit()
    return {"ok": True, "display_name": getattr(user, "display_name", None) or user.name}


@router.post("/link/{token}/open")
def open_link(token: str, response: Response, db: Session = Depends(get_db)):
    link = links.find(db, token)
    state = links.status(link)
    if state == "pending":
        return JSONResponse(status_code=409, content={"pending": True})
    if state != "ok" or link.purpose not in ("handoff", "result"):
        raise HTTPException(410, GONE)
    try:
        link = links.consume(db, token, link.purpose)
    except links.LinkGone as e:
        raise HTTPException(410, GONE) from e
    text = (link.payload or {}).get("text")
    if not isinstance(text, str):
        raise HTTPException(410, GONE)
    if link.purpose == "handoff":
        user = db.get(User, link.user_id) if link.user_id is not None else None
        if user is None:
            raise HTTPException(410, GONE)
        session.issue(response, link.user_id, getattr(user, "session_ver", 0))
        result = {"purpose": "handoff", "text": text}
    else:
        result = {"purpose": "result", "reply": {"text": text}}
    db.commit()
    return result
