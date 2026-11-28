"""登录会话（REQ-0011）：手机号登录后签发的会话 cookie。

会话是 HMAC 签名的无状态令牌，声明里带：用户、会话版本、到期时间。
- 用途和进入凭证、执行令牌分开签名（key 前缀 session|），互相冒充不了。
- 会话版本 ver 存在用户上：退出登录或需要让旧会话作废时把版本加一即可。
- 这个模块只负责签发、读取、清除；「当前用户是谁」由 routes 的 current_user_id 依赖决定（AUTH_MODE）。

其他模块（登录接口、一次性链接落地）只通过 issue / clear / read 三个函数使用会话，不要自己拼 cookie。
"""

import base64
import hashlib
import hmac
import json
import time

from fastapi import Request, Response

from ..config import get_settings

COOKIE = "saydo_session"
TTL_S = 7 * 24 * 3600  # 演示环境一周内免重复登录


def _sign(data: bytes) -> str:
    key = f"session|{get_settings().app_secret}".encode()
    return base64.urlsafe_b64encode(hmac.new(key, data, hashlib.sha256).digest()).decode().rstrip("=")


def encode(user_id: int, ver: int = 0, ttl_s: int = TTL_S) -> str:
    claims = {"uid": user_id, "ver": ver, "exp": int(time.time()) + ttl_s}
    body = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{body}.{_sign(body.encode())}"


def decode(token: str) -> dict | None:
    """校验签名与有效期，返回声明；不合法返回 None。会话版本由调用方对照用户记录。"""
    try:
        body, sig = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, json.JSONDecodeError):
        return None
    if not hmac.compare_digest(sig, _sign(body.encode())):
        return None
    if not isinstance(claims, dict) or claims.get("exp", 0) < time.time() or not isinstance(claims.get("uid"), int):
        return None
    return claims


def issue(response: Response, user_id: int, ver: int = 0, *, secure: bool | None = None) -> None:
    """在响应上写会话 cookie。secure 不传时按 PUBLIC_BASE_URL / APP_H5_URL 是否为 https 决定。"""
    if secure is None:
        secure = get_settings().app_h5_url.startswith("https://")
    response.set_cookie(COOKIE, encode(user_id, ver), max_age=TTL_S, httponly=True, secure=secure,
                        samesite="lax", path="/")


def clear(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


def read(request: Request) -> dict | None:
    """读请求里的会话声明（未登录、签名不对、过期都返回 None）。"""
    token = request.cookies.get(COOKIE, "")
    return decode(token) if token else None
