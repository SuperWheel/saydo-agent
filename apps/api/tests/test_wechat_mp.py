import base64
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET

import pytest
from sqlalchemy import func, select

from app.auth import links
from app.auth.actions import ACTIVE
from app.channels import ImReply, wechat_mp
from app.channels.reply_window import ReplyWindow
from app.channels.wxcrypto import MsgCrypt, parse_xml, sign
from app.config import get_settings
from app.db import get_engine, new_session
from app.models import AuditLog, ChatSession, ImBinding, OneTimeLink, PendingAction
from app.security import password_service

CALLBACK = "/wx/callback"
TOKEN = "fixture-token"
APPID = "wx-fixture-appid"
H5 = "https://saydo.example"
OPENID = "openid-fixture-123"
TO_USER = "gh_fixture"
WAIT_S = 0.2
HANG_S = 0.4


@pytest.fixture
def mp(client, monkeypatch):
    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as executor:
        patch.setenv("WECHAT_MP_ENABLED", "true")
        patch.setenv("WECHAT_MP_TOKEN", TOKEN)
        patch.setenv("WECHAT_MP_APPID", APPID)
        patch.setenv("WECHAT_MP_AES_KEY", "")
        patch.setenv("APP_H5_URL", H5)
        patch.setenv("AUTH_MODE", "demo")
        patch.setattr(wechat_mp, "_window", ReplyWindow(wait_s=WAIT_S, hang_s=HANG_S, executor=executor))
        get_settings.cache_clear()
        yield client
    get_settings.cache_clear()


def _query(offset=0, **extra):
    timestamp, nonce = str(int(time.time()) + offset), "test-nonce"
    return {"timestamp": timestamp, "nonce": nonce, "signature": sign(TOKEN, timestamp, nonce), **extra}


def _message(kind="text", *, content="我还有多少钱", msgid="12345", created="123", event="subscribe"):
    root = ET.Element("xml")
    fields = {"ToUserName": TO_USER, "FromUserName": OPENID, "CreateTime": created, "MsgType": kind}
    if kind == "text":
        fields["Content"] = content
        if msgid is not None:
            fields["MsgId"] = msgid
    elif kind == "event":
        fields["Event"] = event
    for tag, value in fields.items():
        ET.SubElement(root, tag).text = value
    return ET.tostring(root, encoding="unicode")


def _post(client, body, params=None):
    return client.post(CALLBACK, params=_query() if params is None else params, content=body,
                       headers={"Content-Type": "application/xml"})


def _encrypted(body, crypto, params):
    encrypted = crypto.encrypt(body)
    params.update(encrypt_type="aes", openid=OPENID,
                  msg_signature=sign(TOKEN, params["timestamp"], params["nonce"], encrypted))
    return f"<xml><ToUserName>{TO_USER}</ToUserName><Encrypt>{encrypted}</Encrypt></xml>"


def _decode_reply(response, crypto=None):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/xml"
    xml = response.text
    if crypto is not None:
        wrapper = parse_xml(xml)
        xml = crypto.decrypt_message(xml, msg_signature=wrapper["MsgSignature"],
                                     timestamp=wrapper["TimeStamp"], nonce=wrapper["Nonce"])
    reply = ET.fromstring(xml)
    assert reply.findtext("ToUserName") == OPENID
    assert reply.findtext("FromUserName") == TO_USER
    return reply


def _article(response):
    reply = _decode_reply(response)
    assert reply.findtext("MsgType") == "news"
    assert reply.findtext("ArticleCount") == "1"
    article, = reply.findall("Articles/item")
    return {element.tag: element.text for element in article}


def _text(response, crypto=None):
    reply = _decode_reply(response, crypto)
    assert reply.findtext("MsgType") == "text"
    return reply.findtext("Content")


def _token(article):
    prefix = f"{H5}/l/"
    assert article["Url"].startswith(prefix)
    token = article["Url"].removeprefix(prefix)
    assert len(token) >= 20 and "/" not in token
    return token


def _bind_user(client):
    token = _token(_article(_post(client, _message("event"))))
    response = client.post(f"/api/link/{token}/bind")
    assert response.status_code == 200 and response.json()["ok"]
    return token


def _counts(*models):
    with new_session() as db:
        return tuple(db.scalar(select(func.count()).select_from(model)) for model in models)


def _unexpected(*args, **kwargs):
    pytest.fail("请求不应进入此链路。")


def test_default_disabled(client):
    assert not get_settings().wechat_mp_enabled
    assert client.get(CALLBACK).status_code == 404
    assert _post(client, "无效报文").status_code == 404


@pytest.mark.parametrize("missing", ["WECHAT_MP_TOKEN", "WECHAT_MP_APPID"])
def test_incomplete_configuration_returns_404(mp, monkeypatch, missing):
    monkeypatch.setenv("WECHAT_MP_AES_KEY", "A" * 43)
    monkeypatch.setenv(missing, "")
    get_settings.cache_clear()
    assert mp.get(CALLBACK, params=_query()).status_code == 404
    assert _post(mp, "无效报文").status_code == 404


def test_get_validates_signature_and_timestamp(mp, monkeypatch):
    monkeypatch.setenv("WECHAT_MP_APPID", "")
    get_settings.cache_clear()
    echo = "按原样返回 + 空格 "
    response = mp.get(CALLBACK, params=_query(echostr=echo))
    assert response.status_code == 200 and response.text == echo
    assert response.headers["content-type"].startswith("text/plain")
    assert mp.get(CALLBACK, params=_query(signature="forged")).status_code == 403
    assert mp.get(CALLBACK, params=_query(-301)).status_code == 403


def test_post_validates_before_parsing_or_writing(mp, monkeypatch):
    tables = (AuditLog, ImBinding, ChatSession, OneTimeLink)
    before = _counts(*tables)
    monkeypatch.setattr(wechat_mp, "parse_xml", _unexpected)
    monkeypatch.setattr(wechat_mp, "new_session", _unexpected)
    monkeypatch.setattr(wechat_mp, "im_turn", _unexpected)
    assert _post(mp, _message(), _query(signature="forged")).status_code == 403
    assert _post(mp, _message(), _query(-301)).status_code == 403
    assert _counts(*tables) == before


@pytest.mark.parametrize("doctype", ["<!DOCTYPE xml>", '<!DOCTYPE xml [<!ENTITY xxe SYSTEM "file:///unused">]>'])
def test_post_rejects_doctype_before_dialogue(mp, monkeypatch, doctype):
    tables = (AuditLog, ImBinding, ChatSession, OneTimeLink)
    before = _counts(*tables)
    monkeypatch.setattr(wechat_mp, "new_session", _unexpected)
    monkeypatch.setattr(wechat_mp, "im_turn", _unexpected)
    body = _message()
    if "<!ENTITY" in doctype:
        body = body.replace("我还有多少钱", "&xxe;")
    body = doctype + body
    assert _post(mp, body).status_code == 400
    assert _counts(*tables) == before


def test_subscribe_issues_one_bind_link_per_event(mp):
    body = _message("event")
    response = _post(mp, body)
    article = _article(response)
    assert article["Title"] == "绑定手机号，开始使用言行"
    assert article["PicUrl"] == f"{H5}/covers/cover-bind.png"
    assert "欢迎关注言行" in article["Description"] and "10 分钟内有效" in article["Description"]
    _token(article)
    assert _post(mp, body).text == response.text
    with new_session() as db:
        link = db.scalars(select(OneTimeLink)).one()
        assert (link.purpose, link.channel, link.external_id) == ("bind", "wechat_mp", OPENID)


def test_unbound_text_only_returns_bind_card(mp, monkeypatch):
    monkeypatch.setattr(wechat_mp, "im_turn", _unexpected)
    response = _post(mp, _message(content="查余额"))
    article = _article(response)
    assert article["Title"] == "请先绑定手机号"
    assert article["PicUrl"] == f"{H5}/covers/cover-bind.png"
    assert "绑定手机号后才能查询账户" in article["Description"]
    _token(article)
    assert all(phrase not in response.text for phrase in ("元", "尾号", "余额合计"))
    assert _counts(ImBinding, ChatSession, OneTimeLink) == (0, 0, 1)


def test_bind_then_query_balance(mp):
    token = _bind_user(mp)
    assert mp.post(f"/api/link/{token}/bind").status_code == 410
    content = _text(_post(mp, _message()))
    assert "元" in content and "尾号" in content and len(content.encode()) <= 2048
    with new_session() as db:
        binding = db.scalars(select(ImBinding)).one()
        assert (binding.user_id, binding.external_id, binding.channel) == (1, OPENID, "wechat_mp")
        assert db.get(ChatSession, binding.session_id).channel == "wechat_mp"


def test_unsubscribe_preserves_binding_and_resubscribe_welcomes(mp):
    _bind_user(mp)
    for event in ("unsubscribe", "CLICK"):
        response = _post(mp, _message("event", event=event, created="124"))
        assert response.status_code == 200 and response.text == ""
    assert _counts(ImBinding, OneTimeLink) == (1, 1)
    content = _text(_post(mp, _message("event", created="125")))
    assert "欢迎关注言行" in content and "余额" in content and "账单" in content
    assert _counts(ImBinding, OneTimeLink) == (1, 1)


def test_write_is_downgraded_to_one_time_handoff(mp):
    _bind_user(mp)
    request = "给我妈转500"
    article = _article(_post(mp, _message(content=request)))
    assert article["Title"] == "这项操作需要在言行 App 内确认"
    assert article["PicUrl"] == f"{H5}/covers/cover-handoff.png"
    assert "这句话会自动带进言行 App，核对后点发送" in article["Description"]
    token = _token(article)
    with new_session() as db:
        assert db.scalars(select(PendingAction).where(PendingAction.status.in_(ACTIVE))).all() == []
        audit = db.scalars(select(AuditLog).where(AuditLog.event_type == "channel_downgraded")).one()
        assert audit.payload["channel"] == "wechat_mp"
        result = db.scalars(select(OneTimeLink).where(OneTimeLink.purpose == "result")).one()
        assert article["Url"] in result.payload["text"]
    path = f"/api/link/{token}/open"
    opened = mp.post(path).json()
    assert {k: opened[k] for k in ("purpose", "text")} == {"purpose": "handoff", "text": request}
    assert isinstance(opened["user_id"], int)
    assert mp.post(path).status_code == 410


def test_password_guidance_returns_safe_text_without_handoff(mp):
    _bind_user(mp)
    response = _text(_post(mp, _message(content="请修改我的支付密码为938462")))
    assert response == password_service.GUIDE
    with new_session() as db:
        assert db.scalar(select(func.count()).select_from(OneTimeLink).where(OneTimeLink.purpose == "handoff")) == 0
        result = db.scalars(select(OneTimeLink).where(OneTimeLink.purpose == "result")).one()
        assert result.payload["text"] == password_service.GUIDE
        assert db.scalar(select(func.count()).select_from(PendingAction)) == 0


@pytest.mark.parametrize("kind", ["image", "voice", "video", "shortvideo", "location", "link"])
def test_non_text_prompts_for_text_without_dialogue(mp, monkeypatch, kind):
    monkeypatch.setattr(wechat_mp, "im_turn", _unexpected)
    before = _counts(ChatSession, OneTimeLink)
    assert "只支持文字" in _text(_post(mp, _message(kind)))
    assert _counts(ChatSession, OneTimeLink) == before


def _retry_until_late(client, body):
    for _ in range(2):
        start = time.monotonic()
        response = _post(client, body)
        assert response.status_code == 200 and response.text == ""
        assert time.monotonic() - start >= HANG_S - 0.04
    return _post(client, body)


def _result_path(response):
    article = _article(response)
    assert article["Title"] == "回复生成得有点慢，点开查看结果"
    assert article["PicUrl"] == f"{H5}/covers/cover-result.png"
    assert article["Description"] == "链接 10 分钟内有效，只能打开一次。"
    return f"/api/link/{_token(article)}"


def _wait_for_result(client, path):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(path).json()["status"]
        if status == "ok":
            return
        assert status == "pending"
        time.sleep(0.02)
    pytest.fail("后台没有填入查看结果链接。")


def test_slow_reply_publishes_pending_link_on_third_attempt(mp, monkeypatch):
    _bind_user(mp)
    release = threading.Event()
    calls = []
    full_text = "后台生成的完整回复。" * 140

    def slow(db, **kwargs):
        # 模拟对话等待期间没有持有 SQLite 写锁，让链接接口能查到 pending。
        db.rollback()
        calls.append(kwargs["text"])
        assert release.wait(8)
        return ImReply(full_text)

    monkeypatch.setattr(wechat_mp, "im_turn", slow)
    try:
        path = _result_path(_retry_until_late(mp, _message()))
        assert calls == ["我还有多少钱"]
        assert mp.get(path).json()["status"] == "pending"
        assert mp.post(f"{path}/open").status_code == 409
    finally:
        release.set()
    _wait_for_result(mp, path)
    assert mp.post(f"{path}/open").json() == {"purpose": "result", "reply": {"text": full_text}}
    assert mp.post(f"{path}/open").status_code == 410
    assert calls == ["我还有多少钱"]


def test_finish_fills_result_after_full_write_pool_releases(mp, monkeypatch):
    from contextlib import ExitStack
    from app import db as database

    message = wechat_mp._Message(OPENID, subscribe=False)
    with new_session() as db:
        token = links.issue(db, purpose="result", channel="wechat_mp", user_id=1, token=message.token)
        db.commit()
    waiting = threading.Event()
    sleep = database.sleep

    def retry(delay):
        waiting.set()
        sleep(delay)

    monkeypatch.setattr(database, "sleep", retry)
    result = wechat_mp._ResultLink(token, links.url(token), 1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with ExitStack() as held:
            for _ in range(15):
                held.enter_context(get_engine().connect())
            work = pool.submit(message._finish, wechat_mp._Reply("完成"), result, "回填结果")
            assert waiting.wait(2)
            assert mp.get(f"/api/link/{token}").json()["status"] == "pending"
        work.result(timeout=3)
    assert mp.post(f"/api/link/{token}/open").json()["reply"]["text"] == "回填结果"


def test_lifespan_drains_pending_mp_result_before_dispose(tmp_path, monkeypatch):
    import asyncio
    import sqlite3
    from contextlib import closing
    from .conftest import _make_client

    app = _make_client(tmp_path, monkeypatch, llm=False).app
    entered, release = threading.Event(), threading.Event()
    message = wechat_mp._Message(OPENID, subscribe=False)

    def paused(content, user_id):
        entered.set()
        assert release.wait(6)
        return ImReply("停服前回填")

    monkeypatch.setattr(message, "_turn", paused)

    async def run():
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        with new_session() as db:
            db.add(ImBinding(channel="wechat_mp", external_id=OPENID, user_id=1))
            db.commit()
        window = wechat_mp.window()
        monkeypatch.setattr(window, "_hang_s", 0)
        try:
            assert await window.reply("已接单", lambda: message.answer("余额"), on_late=message.late_reply) is None
            assert await asyncio.to_thread(entered.wait, 2)
        finally:
            closing_app = asyncio.create_task(lifespan.__aexit__(None, None, None))
            try:
                async with asyncio.timeout(2):
                    while not window._closed:
                        await asyncio.sleep(0.001)
                assert not closing_app.done()
                assert await window.reply("新消息", _unexpected, on_late=_unexpected) is None
            finally:
                release.set()
                await closing_app

    asyncio.run(run())
    with pytest.raises(AssertionError, match="init_engine"):
        get_engine()
    with closing(sqlite3.connect(tmp_path / "test.db")) as conn:
        assert conn.execute("SELECT json_extract(payload, '$.text') FROM one_time_links").fetchall() == [("停服前回填",)]


@pytest.mark.parametrize("queued", [False, True], ids=["answering", "queued"])
def test_lifespan_persists_restart_reply_before_worker_finishes(tmp_path, monkeypatch, caplog, queued):
    import sqlite3
    from contextlib import closing
    from functools import partial
    from app import main
    from app.db import dispose_engines
    from .conftest import _make_client

    entered, release = threading.Event(), threading.Event()
    message = wechat_mp._Message(OPENID, subscribe=False)

    def paused(content, user_id):
        entered.set()
        assert release.wait(5)
        return ImReply("停服期限之后的结果")

    monkeypatch.setattr(main, "CHANNEL_DRAIN_SECONDS", 0.05)
    monkeypatch.setenv("APP_H5_URL", H5)
    monkeypatch.setattr(message, "_turn", paused)
    worker = None
    try:
        with _make_client(tmp_path, monkeypatch, llm=False) as client:
            with new_session() as db:
                db.add(ImBinding(channel="wechat_mp", external_id=OPENID, user_id=1))
                db.commit()
            window = ReplyWindow(wait_s=0, max_workers=1, max_attempts=1)
            monkeypatch.setattr(wechat_mp, "_window", window)
            if queued:
                window._executor.submit(release.wait, 5)
            reply = partial(window.reply, "消息", lambda: message.answer("余额"), on_late=message.late_reply)
            late = client.portal.call(reply)
            worker = window._entries["消息"].work
            assert _token({"Url": late.article["url"]}) == message.token
            if queued:
                assert not worker.running()
            else:
                assert entered.wait(2)
            path = f"/api/link/{message.token}"
            assert client.get(path).json()["status"] == "pending"
        assert not worker.done()
        assert "仍有 1 项在途任务，数据库连接保留至进程退出" in caplog.text
        with closing(sqlite3.connect(tmp_path / "test.db")) as conn:
            query = "SELECT json_extract(payload, '$.text') FROM one_time_links"
            assert conn.execute(query).fetchall() == [(wechat_mp.RESTART_REPLY,)]
            release.set()
            reply = worker.result(timeout=2)
            assert reply.text == (wechat_mp.RESTART_REPLY if queued else "停服期限之后的结果")
            assert conn.execute(query).fetchall() == [(wechat_mp.RESTART_REPLY,)]
            assert "公众号消息处理失败" not in caplog.text
    finally:
        release.set()
        if worker is not None:
            worker.result(timeout=2)
        dispose_engines()
    with _make_client(tmp_path, monkeypatch, llm=False) as restarted:
        assert restarted.get(path).json()["status"] == "ok"
        assert restarted.post(path + "/open").json() == {"purpose": "result", "reply": {"text": wechat_mp.RESTART_REPLY}}
        assert restarted.post(path + "/open").status_code == 410


def test_restart_notice_write_stops_at_locked_database_deadline(mp, monkeypatch, caplog):
    import asyncio

    with new_session() as db:
        token = links.issue(db, purpose="result", channel="wechat_mp")
        db.commit()
    monkeypatch.setattr(wechat_mp, "RESTART_WRITE_SECONDS", 0.10)
    with new_session() as holder:
        holder.connection()
        start = time.monotonic()
        asyncio.run(wechat_mp.persist_interrupted_results())
        assert time.monotonic() - start < 1
    assert "未能保存公众号重启提示" in caplog.text
    assert mp.get(f"/api/link/{token}").json()["status"] == "pending"


def test_lifespan_gives_both_channels_one_ten_second_deadline(tmp_path, monkeypatch):
    import asyncio
    from app.channels import wecom
    from .conftest import _make_client

    app = _make_client(tmp_path, monkeypatch, llm=False).app

    async def run():
        loop = asyncio.get_running_loop()
        deadlines = []
        both_started = asyncio.Event()

        async def drain(deadline):
            deadlines.append(deadline)
            if len(deadlines) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=1)
            return 0

        async with app.router.lifespan_context(app):
            monkeypatch.setattr(wechat_mp.window(), "shutdown", drain)
            monkeypatch.setattr(wecom, "shutdown", drain)
            before = loop.time()
        assert len(deadlines) == 2 and deadlines[0] == deadlines[1]
        assert before + 10 <= deadlines[0] <= loop.time() + 10

    asyncio.run(run())


def test_third_attempt_can_reply_while_turn_holds_sqlite_write_lock(mp, monkeypatch):
    _bind_user(mp)
    release = threading.Event()
    locked = threading.Event()

    def slow(db, **kwargs):
        # 对话前的绑定查询已开启 BEGIN IMMEDIATE。这里保留该事务直到放行。
        assert db.in_transaction()
        locked.set()
        assert release.wait(8)
        return ImReply("写锁期间，回调已经返回结果链接。")

    monkeypatch.setattr(wechat_mp, "im_turn", slow)
    try:
        start = time.monotonic()
        path = _result_path(_retry_until_late(mp, _message()))
        assert locked.is_set()
        assert time.monotonic() - start < 3
    finally:
        release.set()
    _wait_for_result(mp, path)


def test_third_attempt_can_issue_result_before_work_starts(mp, monkeypatch):
    _bind_user(mp)
    release = threading.Event()
    calls = []

    def answer(db, **kwargs):
        calls.append(kwargs["text"])
        return ImReply("排队结束后生成的回复。")

    monkeypatch.setattr(wechat_mp, "im_turn", answer)
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(release.wait, 8)
        monkeypatch.setattr(wechat_mp, "_window", ReplyWindow(wait_s=WAIT_S, hang_s=HANG_S, executor=executor))
        try:
            path = _result_path(_retry_until_late(mp, _message()))
            assert not calls
            assert mp.get(path).json()["status"] == "pending"
        finally:
            release.set()
        _wait_for_result(mp, path)
        assert mp.post(f"{path}/open").json() == {"purpose": "result", "reply": {"text": "排队结束后生成的回复。"}}
        assert calls == ["我还有多少钱"]
        assert _counts(OneTimeLink) == (2,)


@pytest.mark.parametrize("msgid", ["12345", None])
def test_fast_reply_is_deduplicated_and_truncated(mp, monkeypatch, msgid):
    _bind_user(mp)
    calls = []
    full_text = "这是一段要截断的回复。" * 110

    def answer(db, **kwargs):
        calls.append(kwargs["text"])
        return ImReply(full_text)

    monkeypatch.setattr(wechat_mp, "im_turn", answer)
    body = _message(msgid=msgid)
    response = _post(mp, body)
    content = _text(response)
    assert content.endswith("…") and len(content.encode()) <= 2048 < len(full_text.encode())
    assert _post(mp, body).text == response.text
    assert calls == ["我还有多少钱"]


def test_turn_error_rolls_back_and_hides_details(mp, monkeypatch, caplog):
    _bind_user(mp)
    before = _counts(ImBinding)

    def broken(db, **kwargs):
        db.add(ImBinding(channel="wechat_mp", external_id="错误账号", user_id=1))
        db.flush()
        raise ValueError(f"不应出现在日志。{OPENID}。{TOKEN}。{kwargs['text']}")

    monkeypatch.setattr(wechat_mp, "im_turn", broken)
    assert _text(_post(mp, _message())) == wechat_mp.ERROR_REPLY
    assert _counts(ImBinding) == before
    assert "ValueError" in caplog.text and OPENID[:6] in caplog.text
    assert all(secret not in caplog.text for secret in (OPENID, TOKEN, "我还有多少钱"))


def test_security_mode_checks_both_signatures_and_encrypts_reply(mp, monkeypatch):
    _bind_user(mp)
    key = base64.b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    monkeypatch.setenv("WECHAT_MP_AES_KEY", key)
    get_settings.cache_clear()
    crypto = MsgCrypt(TOKEN, key, APPID)
    params = _query()
    body = _encrypted(_message(), crypto, params)
    before = _counts(AuditLog, ChatSession)
    assert _post(mp, body, {**params, "msg_signature": "forged"}).status_code == 403
    assert _post(mp, body, {**params, "signature": "forged"}).status_code == 403
    invalid_params = _query()
    invalid_inner = _encrypted("<!DOCTYPE xml>" + _message(), crypto, invalid_params)
    assert _post(mp, invalid_inner, invalid_params).status_code == 400
    assert _counts(AuditLog, ChatSession) == before
    response = _post(mp, body, params)
    assert "余额" not in response.text
    assert "元" in _text(response, crypto)


def test_session_mode_rejects_plaintext_callbacks(mp, monkeypatch):
    """公网会话模式下明文签名不覆盖消息体，可被伪造：没配 AES 密钥时回调一律 404，配了才接受（只收密文）。"""
    from app.config import Settings
    # 账号分支给 Settings 加上 auth_mode 字段后走环境变量；字段还没有时用类属性模拟
    monkeypatch.setenv("AUTH_MODE", "session")
    monkeypatch.setattr(Settings, "auth_mode", "session", raising=False)
    get_settings.cache_clear()
    monkeypatch.setattr(wechat_mp, "im_turn", _unexpected)
    assert mp.get(CALLBACK, params=_query(echostr="e")).status_code == 404
    assert _post(mp, _message()).status_code == 404
    key = base64.b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    monkeypatch.setenv("WECHAT_MP_AES_KEY", key)
    get_settings.cache_clear()
    assert mp.get(CALLBACK, params=_query(echostr="e")).text == "e"
    assert _post(mp, _message()).status_code == 400  # 明文报文没有 Encrypt，不进对话链路
    params = _query()
    body = _encrypted(_message("event"), MsgCrypt(TOKEN, key, APPID), params)
    assert _post(mp, body, params).status_code == 200


def test_late_reply_does_not_touch_database(mp, monkeypatch):
    """第 3 次回调的兜底卡片只读内存：模型占着写锁时也能按时回复；令牌写库之前打开显示「生成中」。"""
    message = wechat_mp._Message(OPENID, subscribe=False)
    monkeypatch.setattr(wechat_mp, "new_session", _unexpected)
    monkeypatch.setattr(wechat_mp.links, "issue", _unexpected)
    reply = message.late_reply()
    token = _token({"Url": reply.article["url"]})
    assert mp.get(f"/api/link/{token}").json() == {"purpose": "result", "status": "pending", "needs_login": False}
    assert mp.post(f"/api/link/{token}/open").status_code == 409
    welcome = wechat_mp._Message(OPENID, subscribe=True).late_reply()
    assert welcome.article is None and "发送任意一条消息" in welcome.text
