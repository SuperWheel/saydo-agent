"""微信公众号服务器回调，支持明文和安全模式的 XML 被动回复。

微信等待单次请求最多 5 秒。同一 MsgId 的重试共享后台任务，最后一次等待超时后回复查看结果卡片。
查看结果的链接在对话前提交，以便模型占用 SQLite 写锁时仍能返回卡片。
去重表保存在进程内存中，部署必须使用单 worker。
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from starlette.datastructures import QueryParams

from . import TEXT_ONLY, ImReply, bind, im_turn
from .reply_window import ReplyWindow
from .wecom import ERROR_REPLY
from .wxcrypto import MsgCrypt, WxError, check_signature, news_reply, parse_xml, text_reply, truncate_utf8
from ..auth import links
from ..config import Settings, get_settings
from ..core_mock.seed import catch_up
from ..db import new_session

router = APIRouter()
log = logging.getLogger("saydo.wechat_mp")

CHANNEL = "wechat_mp"
WELCOME = "欢迎关注言行 SayDo Agent。"
BIND_PROMPT = "点开卡片用手机号登录完成绑定，链接 10 分钟内有效、只能打开一次。"
HANDOFF_TITLE = "这项操作需要在言行 App 内确认"
HANDOFF_DESCRIPTION = "点开卡片，这句话会自动带进言行 App，核对后点发送。链接 10 分钟内有效，只能打开一次。"


@dataclass(frozen=True)
class _Reply:
    text: str
    article: dict[str, str] | None = None
    created_at: int = field(default_factory=lambda: int(time.time()))


@dataclass(frozen=True)
class _ResultLink:
    token: str
    url: str
    user_id: int


def _card(title: str, description: str, url: str) -> _Reply:
    return _Reply(description, {"title": title, "description": description, "url": url})


def _error(openid: str, exc: Exception) -> _Reply:
    # 异常详情可能含 SQL 参数或用户原话，日志只记录异常类型。
    log.error("公众号消息处理失败。openid 前六位：%.6s。异常类型：%s。", openid, type(exc).__name__)
    return _Reply(ERROR_REPLY)


class _Message:
    """后台任务和最后一次回调共享同一张卡片及其令牌。"""

    def __init__(self, openid: str, *, subscribe: bool):
        self.openid = openid
        self.subscribe = subscribe
        self._lock = threading.Lock()
        self._prepared: _Reply | _ResultLink | None = None
        self._completed: _Reply | None = None

    def _prepare_locked(self) -> _Reply | _ResultLink:
        if self._prepared is not None:
            return self._prepared
        with new_session() as db:
            binding = bind(db, CHANNEL, self.openid, auto_bind=False)
            if binding is None:
                token = links.issue(db, purpose="bind", channel=CHANNEL, external_id=self.openid)
                title = "绑定手机号，开始使用言行" if self.subscribe else "请先绑定手机号"
                lead = WELCOME if self.subscribe else "绑定手机号后才能查询账户。"
                prepared = _card(title, lead + BIND_PROMPT, links.url(token))
            elif self.subscribe:
                prepared = _Reply(WELCOME + "你可以直接提问余额、账单和卡片状态。")
            else:
                token = links.issue(db, purpose="result", channel=CHANNEL, external_id=self.openid,
                                    user_id=binding.user_id)
                prepared = _ResultLink(token, links.url(token), binding.user_id)
            db.commit()
        self._prepared = prepared
        return prepared

    def late_reply(self) -> _Reply:
        try:
            with self._lock:
                if self._completed is not None:
                    return self._completed
                prepared = self._prepare_locked()
            if isinstance(prepared, _Reply):
                return prepared
            return _card("回复生成得有点慢，点开查看结果", "链接 10 分钟内有效，只能打开一次。", prepared.url)
        except Exception as exc:
            return _error(self.openid, exc)

    def _turn(self, content: str, user_id: int) -> ImReply:
        with new_session() as db:
            try:
                # 签发结果链接之后可能发生改绑，交给对话的账号须仍与链接一致。
                binding = bind(db, CHANNEL, self.openid, auto_bind=False)
                if binding is None or binding.user_id != user_id:
                    return ImReply(ERROR_REPLY)
                return im_turn(db, channel=CHANNEL, external_id=self.openid, text=content, auto_bind=False)
            except Exception:
                db.rollback()
                raise

    def _finish(self, response: _Reply, full_text: str) -> _Reply:
        with self._lock:
            self._completed = response
            prepared = self._prepared
        if isinstance(prepared, _ResultLink):
            try:
                with new_session() as db:
                    links.fill_result(db, prepared.token, full_text)
                    db.commit()
            except Exception as exc:
                _error(self.openid, exc)
        return response

    def answer(self, content: str) -> _Reply:
        if self.subscribe:
            return self.late_reply()
        try:
            with new_session() as db:
                catch_up(db)
            with self._lock:
                prepared = self._prepare_locked()
            if isinstance(prepared, _Reply):
                return prepared
            reply = self._turn(content, prepared.user_id)
            full_text = reply.text
            response = _Reply(reply.text)
            if reply.downgraded:
                if not reply.link:
                    raise ValueError("渠道降权回复缺少办理链接。")
                response = _card(HANDOFF_TITLE, HANDOFF_DESCRIPTION, reply.link)
                if reply.link not in full_text:
                    full_text = f"{full_text}\n{reply.link}"
        except Exception as exc:
            response = _error(self.openid, exc)
            full_text = response.text
        return self._finish(response, full_text)


_window = ReplyWindow[_Reply](wait_s=4.5, hang_s=14, ttl_s=300)
_messages: WeakValueDictionary[tuple[ReplyWindow[_Reply], str], _Message] = WeakValueDictionary()
_messages_lock = threading.Lock()


def window() -> ReplyWindow[_Reply]:
    return _window


async def _dispatch(message: dict[str, str]) -> _Reply | None:
    kind = message.get("MsgType")
    subscribe = kind == "event" and message.get("Event") == "subscribe"
    if kind == "event" and not subscribe:
        return None
    if kind != "text" and not subscribe:
        return _Reply(TEXT_ONLY)

    openid = message["FromUserName"]
    created = message.get("CreateTime", "")
    if subscribe:
        key = f"evt:{openid}:{created}"
    else:
        message_id = message.get("MsgId") or f"{openid}:{created}"
        key = f"msg:{message_id}"
    active_window = window()
    with _messages_lock:
        # 排队的任务和进行中的回调持有强引用，完成后无需再保留令牌。
        state = _messages.setdefault((active_window, key), _Message(openid, subscribe=subscribe))
    return await active_window.reply(key, lambda: state.answer(message.get("Content", "")), on_late=state.late_reply)


def _verified_settings(query: QueryParams) -> Settings:
    settings = get_settings()
    if not settings.wechat_mp_ready:
        raise HTTPException(404)
    try:
        check_signature(settings.wechat_mp_token, query.get("timestamp", ""), query.get("nonce", ""),
                        query.get("signature", ""))
    except WxError as exc:
        raise HTTPException(403) from exc
    return settings


def _decode(body: bytes, settings: Settings, query: QueryParams) -> tuple[dict[str, str], MsgCrypt | None]:
    try:
        message = parse_xml(body)
        if not settings.wechat_mp_aes_key:
            return message, None
        encrypted = message["Encrypt"]
    except (KeyError, WxError) as exc:
        raise HTTPException(400) from exc

    timestamp, nonce = query.get("timestamp", ""), query.get("nonce", "")
    msg_signature = query.get("msg_signature", "")
    try:
        check_signature(settings.wechat_mp_token, timestamp, nonce, msg_signature, encrypted)
    except WxError as exc:
        raise HTTPException(403) from exc
    try:
        crypt = MsgCrypt(settings.wechat_mp_token, settings.wechat_mp_aes_key, settings.wechat_mp_appid)
        inner = crypt.decrypt_message(body, msg_signature=msg_signature, timestamp=timestamp, nonce=nonce)
        return parse_xml(inner), crypt
    except WxError as exc:
        raise HTTPException(400) from exc


@router.get("/wx/callback", response_class=PlainTextResponse)
async def verify_callback(request: Request) -> PlainTextResponse:
    query = request.query_params
    _verified_settings(query)
    return PlainTextResponse(query.get("echostr", ""))


@router.post("/wx/callback")
async def receive_callback(request: Request) -> Response:
    query = request.query_params
    settings = _verified_settings(query)
    # 只从验签后的 XML 读取身份，加密方式由服务端配置决定。
    message, crypt = _decode(await request.body(), settings, query)
    to_user, from_user = message.get("FromUserName"), message.get("ToUserName")
    if not (to_user and from_user and message.get("MsgType")):
        raise HTTPException(400)
    reply = await _dispatch(message)
    xml = ""
    if reply is not None:
        if reply.article is None:
            xml = text_reply(to_user, from_user, truncate_utf8(reply.text, max_bytes=2048), create_time=reply.created_at)
        else:
            xml = news_reply(to_user, from_user, [reply.article], create_time=reply.created_at)
        if crypt is not None:
            xml = crypt.encrypt_reply(xml, timestamp=query["timestamp"], nonce=query["nonce"])
    return Response(xml, media_type="application/xml")
