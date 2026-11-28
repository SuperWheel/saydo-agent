"""微信公众号服务器回调，支持明文和安全模式的 XML 被动回复。

微信等待单次请求最多 5 秒。同一 MsgId 的重试共享后台任务，最后一次等待超时后回复查看结果卡片。
查看结果的链接令牌在收到消息时于内存生成，兜底卡片不写库，模型占用 SQLite 写锁时仍能按时回复。
公网（AUTH_MODE=session）只接受安全模式：明文签名不覆盖消息体。
去重表保存在进程内存中，部署必须使用单 worker。
"""

import asyncio
import logging
import threading
import time
from contextvars import Context
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from starlette.datastructures import QueryParams

from . import TEXT_ONLY, ImReply, bind, im_turn
from .reply_window import ReplyWindow
from .wecom import ERROR_REPLY
from .wxcrypto import MsgCrypt, WxError, check_signature, news_reply, parse_xml, text_reply, truncate_utf8
from ..auth import links
from ..config import Settings, get_settings
from ..core_mock.seed import catch_up
from ..db import is_database_busy, new_session, remaining_write_wait, write_wait_budget

router = APIRouter()
log = logging.getLogger("saydo.wechat_mp")

CHANNEL = "wechat_mp"
WELCOME = "欢迎关注言行 SayDo Agent。"
BIND_PROMPT = "点开卡片用手机号登录完成绑定，链接 10 分钟内有效、只能打开一次。"
HANDOFF_TITLE = "这项操作需要在言行 App 内确认"
HANDOFF_DESCRIPTION = "点开卡片，这句话会自动带进言行 App，核对后点发送。链接 10 分钟内有效，只能打开一次。"
RESTART_REPLY = "服务刚刚重启，这条消息没有处理完。请回到公众号重新发送一次。"
RESTART_WRITE_SECONDS = 2


@dataclass(frozen=True)
class _Reply:
    text: str
    article: dict[str, str] | None = None
    created_at: int = field(default_factory=lambda: int(time.time()))
    result_token: str | None = None


@dataclass(frozen=True)
class _ResultLink:
    token: str
    url: str
    user_id: int


def _card(title: str, description: str, url: str, cover: str, *, result_token: str | None = None) -> _Reply:
    # 封面放在网页静态目录 public/covers（900×383，聊天里单条图文只显示中间裁出的方图）
    return _Reply(description, {"title": title, "description": description, "url": url,
                                "picurl": links.site_url(f"/covers/cover-{cover}.png")}, result_token=result_token)


def _error(openid: str, exc: Exception) -> _Reply:
    # 异常详情可能含 SQL 参数或用户原话，日志只记录异常类型。
    log.error("公众号消息处理失败。openid 前六位：%.6s。异常类型：%s。", openid, type(exc).__name__)
    return _Reply(ERROR_REPLY)


class _Message:
    """一条消息的后台任务和最后一次回调共享同一个链接令牌。

    令牌在收到消息时就在内存里生成，「查看结果」卡片因此不用写库：第 3 次回调到达时，模型可能正占着
    SQLite 写锁，兜底回复如果再去写库，可能等上十几秒，错过微信的时限。数据库里的链接由后台任务写入
    （未绑定写绑定链接，已绑定写结果链接），用的是同一个令牌。
    """

    def __init__(self, openid: str, *, subscribe: bool):
        self.openid = openid
        self.subscribe = subscribe
        self.token = links.new_token()
        self._lock = threading.Lock()
        self._completed: _Reply | None = None

    def _prepare(self) -> _Reply | _ResultLink:
        with new_session() as db:
            binding = bind(db, CHANNEL, self.openid, auto_bind=False)
            if binding is not None and self.subscribe:
                prepared = _Reply(WELCOME + "你可以直接提问余额、账单和卡片状态。")
            elif not links.issue_reserved(db, self.token, "result" if binding else "bind", CHANNEL, self.openid,
                                          binding.user_id if binding else None):
                prepared = _Reply(RESTART_REPLY)
            elif binding is None:
                title = "绑定手机号，开始使用言行" if self.subscribe else "请先绑定手机号"
                lead = WELCOME if self.subscribe else "绑定手机号后才能查询账户。"
                prepared = _card(title, lead + BIND_PROMPT, links.url(self.token), "bind")
            else:
                prepared = _ResultLink(self.token, links.url(self.token), binding.user_id)
            db.commit()
        links.release(self.token)
        return prepared

    def late_reply(self) -> _Reply:
        """第 3 次回调仍未完成时的回复。只读内存，不碰数据库。"""
        with self._lock:
            if self._completed is not None:
                return self._completed
        if self.subscribe:
            return _Reply(WELCOME + "发送任意一条消息即可收到绑定手机号的卡片。")
        # 未绑定用户的后台任务会用这个令牌写绑定链接，点开就是绑定页；写库之前打开显示「生成中」
        links.reserve(self.token)
        return _card("回复生成得有点慢，点开查看结果", "链接 10 分钟内有效，只能打开一次。", links.url(self.token), "result",
                     result_token=self.token)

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

    def _finish(self, response: _Reply, prepared: _Reply | _ResultLink | None, full_text: str) -> _Reply:
        with self._lock:
            self._completed = response
        if isinstance(prepared, _ResultLink):
            # 只填仍为空的结果，超时重试也保留已发布的提示或完整回复。
            for attempt in range(2):
                try:
                    with write_wait_budget(background=True), new_session() as db:
                        links.fill_result(db, prepared.token, full_text)
                        db.commit()
                    break
                except Exception as exc:
                    if attempt or not is_database_busy(exc):
                        _error(self.openid, exc)
                        break
        return response

    @write_wait_budget(background=True)
    def answer(self, content: str) -> _Reply:
        prepared: _Reply | _ResultLink | None = None
        try:
            with new_session() as db:
                catch_up(db)
            prepared = self._prepare()
            if isinstance(prepared, _Reply):
                return self._finish(prepared, None, prepared.text)
            reply = self._turn(content, prepared.user_id)
            full_text = reply.text
            response = _Reply(reply.text)
            if reply.downgraded and reply.link:
                response = _card(HANDOFF_TITLE, HANDOFF_DESCRIPTION, reply.link, "handoff")
                if reply.link not in full_text:
                    full_text = f"{full_text}\n{reply.link}"
        except Exception as exc:
            response = _error(self.openid, exc)
            full_text = response.text
        return self._finish(response, prepared, full_text)


_window: ReplyWindow[_Reply] | None = None
_messages: WeakValueDictionary[tuple[ReplyWindow[_Reply], str], _Message] = WeakValueDictionary()
_messages_lock = threading.Lock()


def startup() -> None:
    global _window
    _window = ReplyWindow(wait_s=4.5, hang_s=14, ttl_s=300)


def window() -> ReplyWindow[_Reply]:
    assert _window is not None
    return _window


async def persist_interrupted_results() -> None:
    deadline = time.monotonic() + RESTART_WRITE_SECONDS

    def persist():
        with write_wait_budget(background=True, timeout=max(0, deadline - time.monotonic())), new_session() as db:
            tokens = [r.result_token for r in window().pending_fallbacks() if r.result_token is not None]
            conn = db.connection()
            if conn.dialect.name == "postgresql":
                ms = max(1, int(1000 * remaining_write_wait()))
                conn.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": str(ms)})
            if remaining_write_wait() <= 0:
                raise TimeoutError
            links.interrupt_results(db, CHANNEL, tokens, RESTART_REPLY)
            if remaining_write_wait() <= 0:
                raise TimeoutError
            db.commit()

    try:
        async with asyncio.timeout(RESTART_WRITE_SECONDS):
            await asyncio.to_thread(persist)
    except Exception as exc:
        log.warning("停服时未能保存公众号重启提示：%s", type(exc).__name__)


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
    return await active_window.reply(key, lambda: Context().run(state.answer, message.get("Content", "")), on_late=state.late_reply)


def _verified_settings(query: QueryParams) -> Settings:
    settings = get_settings()
    if not settings.wechat_mp_ready:
        if settings.wechat_mp_enabled and settings.wechat_mp_plaintext_blocked:
            log.warning("公网会话模式下公众号必须使用安全模式：请配置 WECHAT_MP_AES_KEY 与 WECHAT_MP_APPID")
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
