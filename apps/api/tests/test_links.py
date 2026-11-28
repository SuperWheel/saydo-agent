"""一次性链接的预取、绑定与办理流程。"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import calendar, clock
from app.auth import links, session
from app.channels import im_turn
from app.db import new_session
from app.models import Account, AuditLog, ImBinding, OneTimeLink, User
from app.routes import current_user_id, link as link_routes


def issue(purpose, **kwargs):
    with new_session() as db:
        token = links.issue(db, purpose=purpose, channel="wechat_mp", **kwargs)
        db.commit()
    return token


def assert_gone(response):
    assert response.status_code == 410
    assert response.json() == {"detail": "链接已失效，请回到公众号重新获取"}
    assert "set-cookie" not in response.headers


def test_bind_survives_prefetch_and_only_stores_hash(client):
    del client.headers["X-Entry-Token"]
    token = issue("bind", external_id="o_test")
    path = f"/api/link/{token}"
    with new_session() as db:
        row = db.scalars(select(OneTimeLink)).one()
        values = [getattr(row, c.name) for c in OneTimeLink.__table__.columns]
        assert token not in repr(values)
        assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert row.expires_at - row.created_at == timedelta(minutes=10)
        user = db.get(User, 1)
        display_name = getattr(user, "display_name", None) or user.name
    for _ in range(2):
        assert client.get(path).json() == {"purpose": "bind", "status": "ok", "needs_login": False}
    assert client.post(f"{path}/bind").json() == {"ok": True, "display_name": display_name}
    assert_gone(client.post(f"{path}/bind"))
    assert client.get(path).json()["status"] == "used"
    with new_session() as db:
        binding = db.scalars(select(ImBinding)).one()
        assert (binding.channel, binding.external_id, binding.user_id) == ("wechat_mp", "o_test", 1)
        event = db.scalars(select(AuditLog).where(AuditLog.event_type == "im_bound")).one()
        assert event.payload == {"channel": "wechat_mp", "user_id": 1, "rebound": False}


def test_bind_and_open_consume_once_while_calendar_is_paused(client, monkeypatch):
    clock.travel(timedelta(days=1))
    bind = issue("bind", external_id="o_calendar")
    handoff = issue("handoff", user_id=1, payload={"text": "查看余额"})
    started, release = Event(), Event()
    catch_up = calendar.catch_up

    def paused(db, today):
        started.set()
        assert release.wait(5)
        return catch_up(db, today)

    monkeypatch.setattr(calendar, "catch_up", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        ledger = pool.submit(client.get, "/api/accounts")
        try:
            assert started.wait(2)
            for path in (f"/api/link/{bind}/bind", f"/api/link/{handoff}/open"):
                assert client.post(path).status_code == 200
                assert_gone(client.post(path))
            assert not ledger.done()
        finally:
            release.set()
        assert ledger.result().status_code == 200


def test_expired_bind_does_not_create_binding(client):
    token = issue("bind", external_id="o_expired")
    clock.travel(timedelta(minutes=11))
    assert client.get(f"/api/link/{token}").json()["status"] == "expired"
    assert_gone(client.post(f"/api/link/{token}/bind"))
    with new_session() as db:
        assert db.scalar(select(ImBinding)) is None
        assert links.find(db, token).used_at is None


def test_rebind_clears_old_session_and_preserves_accounts(client, monkeypatch):
    accounts = select(Account.id, Account.name, Account.balance_fen).where(Account.user_id == 1).order_by(Account.id)
    with new_session() as db:
        db.add(ImBinding(channel="wechat_mp", external_id="o_rebind", user_id=1, session_id="old_session"))
        db.add(User(id=2, name="新用户", phone_masked="139****0002"))
        original = db.execute(accounts).all()
        assert original
        db.commit()
    token = issue("bind", external_id="o_rebind")
    monkeypatch.setitem(client.app.dependency_overrides, current_user_id, lambda: 2)
    assert client.post(f"/api/link/{token}/bind").status_code == 200
    with new_session() as db:
        binding = db.scalars(select(ImBinding)).one()
        assert (binding.user_id, binding.session_id) == (2, None)
        assert db.execute(accounts).all() == original
        event = db.scalars(select(AuditLog).where(AuditLog.event_type == "im_bound")).one()
        assert event.payload == {"channel": "wechat_mp", "user_id": 2, "rebound": True}
        reply = im_turn(db, channel="wechat_mp", external_id="o_rebind", text="给我妈转500", auto_bind=False)
        assert reply.downgraded and reply.text.endswith(reply.link)
        handoff = links.find(db, reply.link.rsplit("/", 1)[1])
        assert (handoff.channel, handoff.user_id, handoff.payload) == ("wechat_mp", 2, {"text": "给我妈转500"})


def test_handoff_logs_in_bound_user_once(client):
    del client.headers["X-Entry-Token"]
    with new_session() as db:
        db.add(User(id=2, name="绑定用户", phone_masked="139****0002"))
        db.commit()
    token = issue("handoff", user_id=2, payload={"text": "给我妈转500"})
    path = f"/api/link/{token}/open"
    response = client.post(path)
    assert response.json() == {"purpose": "handoff", "text": "给我妈转500", "user_id": 2}
    assert session.decode(response.cookies["saydo_session"])["uid"] == 2
    client.cookies.clear()
    assert_gone(client.post(path))


def test_result_can_be_polled_until_ready(client):
    token = issue("result")
    path = f"/api/link/{token}"
    assert client.get(path).json() == {"purpose": "result", "status": "pending", "needs_login": False}
    pending = client.post(f"{path}/open")
    assert pending.status_code == 409 and pending.json() == {"pending": True}
    with new_session() as db:
        with pytest.raises(links.LinkPending):
            links.consume(db, token, "result")
        assert links.find(db, token).used_at is None
        links.fill_result(db, token, "完整回复")
        db.commit()
    assert client.get(path).json()["status"] == "ok"
    result = client.post(f"{path}/open")
    assert result.json() == {"purpose": "result", "reply": {"text": "完整回复"}}
    assert "set-cookie" not in result.headers
    assert_gone(client.post(f"{path}/open"))


def test_restart_only_fills_unfinished_public_account_results(client):
    ready = issue("result")
    pending = issue("result")
    bind_token = issue("bind", external_id="wx-user")
    handoff = issue("handoff", user_id=1, payload={"text": "办理原话"})
    with new_session() as db:
        other = links.issue(db, purpose="result", channel="wecom")
        links.fill_result(db, ready, "完整回复")
        db.commit()
        links.interrupt_results(db, "wechat_mp", [], "重启提示")
        db.commit()
        links.fill_result(db, ready, "重复提交")
        links.fill_result(db, pending, "迟到的结果")
        db.commit()
        assert links.find(db, ready).payload == {"text": "完整回复"}
        assert links.find(db, pending).payload == {"text": "重启提示"}
        assert links.find(db, other).payload is None and links.find(db, bind_token).payload is None
        assert links.find(db, handoff).payload == {"text": "办理原话"}


@pytest.mark.parametrize("token", ["absent", "x" * 65])
def test_invalid_link(client, token):
    path = f"/api/link/{token}"
    assert client.get(path).json() == {"purpose": None, "status": "invalid", "needs_login": False}
    assert_gone(client.post(f"{path}/open"))
    assert_gone(client.post(f"{path}/bind"))


def test_wrong_purpose_preserves_links(client):
    bind_token = issue("bind", external_id="o_wrong")
    handoff = issue("handoff", user_id=1, payload={"text": "办理"})
    result = issue("result")
    assert_gone(client.post(f"/api/link/{bind_token}/open"))
    assert_gone(client.post(f"/api/link/{handoff}/bind"))
    assert_gone(client.post(f"/api/link/{result}/bind"))
    assert client.get(f"/api/link/{bind_token}").json()["status"] == "ok"
    assert client.get(f"/api/link/{handoff}").json()["status"] == "ok"
    assert client.get(f"/api/link/{result}").json()["status"] == "pending"


def test_only_bind_requires_login_in_session_mode(client, monkeypatch):
    monkeypatch.setattr(link_routes, "get_settings", lambda: SimpleNamespace(auth_mode="session"))
    token = issue("bind", external_id="o_login")
    client.cookies.clear()
    assert client.get(f"/api/link/{token}").json()["needs_login"] is True
    result = issue("result")
    assert client.get(f"/api/link/{result}").json()["needs_login"] is False
    client.cookies.set(session.COOKIE, session.encode(1))
    assert client.get(f"/api/link/{token}").json()["needs_login"] is False


def test_consume_only_once(client):
    token = issue("bind", external_id="o_once")
    with new_session() as db:
        assert links.consume(db, token, "bind").used_at == clock.now()
        with pytest.raises(links.LinkGone):
            links.consume(db, token, "bind")


def test_concurrent_open_has_one_winner(client):
    token = issue("result", payload={"text": "已完成"})
    barrier = Barrier(2)

    def open_result():
        with new_session() as db:
            barrier.wait(timeout=5)
            try:
                links.consume(db, token, "result")
            except links.LinkGone:
                return "gone"
            db.commit()
            return "opened"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(open_result) for _ in range(2)]
        assert sorted(f.result() for f in futures) == ["gone", "opened"]


def test_mp_requires_explicit_binding_while_wecom_auto_binds(client):
    with new_session() as db:
        reply = im_turn(db, channel="wechat_mp", external_id="o_new", text="查余额", auto_bind=False)
        assert reply.unbound and "元" not in reply.text
        assert db.scalar(select(ImBinding)) is None
        reply = im_turn(db, channel="wecom", external_id="staff", text="查余额", user_id=1)
        assert not reply.unbound and "元" in reply.text
        binding = db.scalars(select(ImBinding)).one()
        assert (binding.channel, binding.external_id, binding.user_id) == ("wecom", "staff", 1)


def test_rebind_revokes_old_account_links(client):
    """微信号从账号 1 改绑到 2：1 名下没用掉的办理、结果链接全部作废，不能再兑换。"""
    with new_session() as db:
        db.add(ImBinding(channel="wechat_mp", external_id="o_move", user_id=1))
        db.add(ImBinding(channel="wechat_mp", external_id="o_other", user_id=1))
        db.add(User(id=2, name="新用户", phone_masked="139****0002"))
        reply = im_turn(db, channel="wechat_mp", external_id="o_move", text="给我妈转500", auto_bind=False)
        db.commit()
    handoff = reply.link.rsplit("/l/", 1)[1]
    result = issue("result", external_id="o_move", user_id=1, payload={"text": "账号 1 的余额"})
    other = issue("handoff", external_id="o_other", user_id=1, payload={"text": "别的微信号"})
    token = issue("bind", external_id="o_move")
    client.app.dependency_overrides[current_user_id] = lambda: 2
    try:
        assert client.post(f"/api/link/{token}/bind").status_code == 200
    finally:
        client.app.dependency_overrides.pop(current_user_id)
    for t in (handoff, result):
        assert client.get(f"/api/link/{t}").json()["status"] == "used"
        assert_gone(client.post(f"/api/link/{t}/open"))
    assert client.post(f"/api/link/{other}/open").status_code == 200  # 别的微信号的链接不受影响


def test_open_checks_current_binding(client):
    """签发后绑定被改掉（不经过绑定链接）：兑换时核对绑定，不一致就拒绝且不登录任何账号。"""
    with new_session() as db:
        db.add(ImBinding(channel="wechat_mp", external_id="o_check", user_id=1))
        db.add(User(id=2, name="新用户", phone_masked="139****0002"))
        db.commit()
    token = issue("handoff", external_id="o_check", user_id=1, payload={"text": "给我妈转500"})
    with new_session() as db:
        db.scalars(select(ImBinding).where(ImBinding.external_id == "o_check")).one().user_id = 2
        db.commit()
    assert_gone(client.post(f"/api/link/{token}/open"))
    with new_session() as db:
        assert links.find(db, token).used_at is None


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Origin": "null"},
                                     {"Origin": "", "Referer": "https://evil.example/form"}, {"Origin": ""}])
def test_cross_site_post_is_rejected_without_consuming(client, headers):
    """别的网站用表单提交兑换链接：拒绝，不写会话、不消耗链接、不改绑定。"""
    handoff = issue("handoff", user_id=1, payload={"text": "给我妈转500"})
    bind_token = issue("bind", external_id="o_csrf")
    for path in (f"/api/link/{handoff}/open", f"/api/link/{bind_token}/bind"):
        r = client.post(path, headers=headers)
        assert r.status_code == 403 and "set-cookie" not in r.headers
    assert client.get(f"/api/link/{handoff}").json()["status"] == "ok"
    with new_session() as db:
        assert db.scalar(select(ImBinding).where(ImBinding.external_id == "o_csrf")) is None


def test_same_site_referer_and_h5_origin_are_accepted(client, monkeypatch):
    monkeypatch.setenv("APP_H5_URL", "https://saydo.example")
    from app.config import get_settings
    get_settings.cache_clear()
    a = issue("handoff", user_id=1, payload={"text": "一"})
    b = issue("handoff", user_id=1, payload={"text": "二"})
    assert client.post(f"/api/link/{a}/open", headers={"Origin": "", "Referer": "http://testserver/l/x"}).status_code == 200
    assert client.post(f"/api/link/{b}/open", headers={"Origin": "https://saydo.example"}).status_code == 200
