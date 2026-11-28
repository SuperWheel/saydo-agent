"""手机号登录、会话撤销和本人重置通过公开接口验证。"""

import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import audit
from app.auth import login
from app.config import get_settings
from app.core_mock import ledger
from app.core_mock.wealth import PRODUCTS
from app.db import new_session
from app.models import (Account, AuditLog, Card, Contact, DebitAgreement, ImBinding, PaymentConsent,
                        SmsLogin, Transaction, User, WealthHolding, WealthProduct)

from .conftest import _make_client, enter
from .test_seed_users import _assert_legacy_snapshot, _snapshot

A = "13800001234"
B = "13900005678"
COOKIE = "saydo_session"


@pytest.fixture
def browser(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "session")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("APP_H5_URL", "http://testserver")
    with _make_client(tmp_path, monkeypatch, llm=False) as client:
        yield client
    get_settings.cache_clear()


def send(client, phone=A):
    return client.post("/api/auth/sms", json={"phone": phone})


def get_code(client, phone=A):
    response = send(client, phone)
    assert response.status_code == 200, response.text
    return response.json()["demo_code"]


def submit(client, code, phone=A):
    return client.post("/api/auth/login", json={"phone": phone, "code": code})


def sign_in(client, phone=A):
    response = submit(client, get_code(client, phone), phone)
    assert response.status_code == 200, response.text
    return response.json()


def advance(monkeypatch, seconds):
    later = login.time() + seconds
    monkeypatch.setattr(login, "time", lambda: later)


def assert_login_required(response):
    assert response.status_code == 401
    assert response.headers["X-Login-Required"] == "1"


def spend(user_id, amount_fen):
    with new_session() as db:
        account = db.scalars(select(Account).where(Account.user_id == user_id, Account.kind == "debit")).one()
        ledger.post(db, account=account, direction="out", amount_fen=amount_fen, counterparty="测试商户",
                    contra_code="CLEARING:UNIONPAY")
        db.commit()


def balance(client):
    response = client.get("/api/accounts")
    assert response.status_code == 200, response.text
    return next(row["balance"] for row in response.json() if row["name"] == "Ⅰ类借记卡")


def test_sms_replies_with_six_digits_and_stores_hashes(browser):
    response = send(browser)
    code = response.json()["demo_code"]
    assert response.status_code == 200 and re.fullmatch("[0-9]{6}", code)
    assert response.json() == {"sent": True, "ttl_s": 300, "demo_code": code}
    with new_session() as db:
        row = db.scalars(select(SmsLogin)).one()
        assert re.fullmatch("[0-9a-f]{64}", row.phone_hash)
        assert re.fullmatch("[0-9a-f]{64}", row.code_hash)
        assert row.attempts == 0


def test_sms_hides_code_outside_demo(browser, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    assert send(browser).json() == {"sent": True, "ttl_s": 300, "demo_code": None}


@pytest.mark.parametrize("phone", ["12800001234", "23800001234", "1380000123", "138000012345",
                                  "１３８００００１２３４", 13800001234, None])
def test_sms_rejects_invalid_phone(browser, phone):
    assert send(browser, phone).status_code == 400
    with new_session() as db:
        assert db.scalar(select(SmsLogin)) is None


def test_resend_boundary_and_replacement(browser, monkeypatch):
    monkeypatch.setattr(login, "time", lambda: 1000)
    codes = iter([123, 456])
    monkeypatch.setattr(login.secrets, "randbelow", lambda _: next(codes))
    old = get_code(browser)
    advance(monkeypatch, 29.99)
    assert send(browser).status_code == 429
    advance(monkeypatch, 0.01)
    assert get_code(browser) == "000456"
    assert submit(browser, old).status_code == 401


def test_expiry_boundary(browser, monkeypatch):
    monkeypatch.setattr(login, "time", lambda: 1000)
    code = get_code(browser)
    advance(monkeypatch, 300)
    response = submit(browser, code)
    assert response.status_code == 401 and "set-cookie" not in response.headers


def test_five_failures_invalidate_code_and_keep_send_cooldown(browser, monkeypatch):
    code = get_code(browser)
    wrong = "000000" if code != "000000" else "000001"
    for value in [123, None, wrong, wrong, wrong]:
        response = submit(browser, value)
        assert response.status_code == 401 and "set-cookie" not in response.headers
    assert submit(browser, code).status_code == 401
    assert send(browser).status_code == 429
    with new_session() as db:
        failures = db.scalars(select(AuditLog).where(AuditLog.event_type == "login_failed")).all()
        assert len(failures) == 6 and all(log.payload == {"phone_tail": "1234"} for log in failures)
    advance(monkeypatch, 30)
    assert sign_in(browser)["created"]


def test_first_login_creates_seed_and_consumes_code(browser):
    code = get_code(browser)
    with new_session() as db:
        phone_hash = db.scalars(select(SmsLogin.phone_hash)).one()
    response = submit(browser, code)
    uid = response.json()["user"]["id"]
    user_view = {"id": uid, "display_name": "用户 1234", "phone_tail": "1234"}
    assert response.status_code == 200 and uid != 1
    assert response.json() == {"user": user_view, "created": True}
    assert "HttpOnly" in response.headers["set-cookie"] and "SameSite=lax" in response.headers["set-cookie"]
    assert browser.get("/api/me").json() == {"user": user_view, "auth_mode": "session"}
    assert browser.get("/api/accounts").headers["X-Entry-Required"] == "1"
    enter(browser)
    assert balance(browser) == "28,650.32"
    with new_session() as db:
        user = db.get(User, uid)
        assert user.phone_masked == "138****1234" and user.phone_hash == phone_hash
        assert db.get(SmsLogin, phone_hash).code_hash == ""  # 验证码已作废，发送时间保留给重发限制
        for model in [Account, Contact, Card, WealthHolding, DebitAgreement, PaymentConsent]:
            count = select(func.count()).select_from(model)
            assert db.scalar(count.where(model.user_id == uid)) == db.scalar(count.where(model.user_id == 1)) > 0
        txns = select(func.count(Transaction.id)).join(Account, Account.id == Transaction.account_id)
        assert db.scalar(txns.where(Account.user_id == uid)) == db.scalar(txns.where(Account.user_id == 1)) > 0
        _assert_legacy_snapshot(_snapshot(db, uid))
        events = db.scalars(select(AuditLog).where(AuditLog.event_type.in_(["account_created", "login_succeeded"]))).all()
        assert len(events) == 2 and all(A not in str(log.payload) for log in events)
    assert submit(browser, code).status_code == 401
    assert send(browser).status_code == 429


def test_returning_user_keeps_changes_after_logout(browser, monkeypatch):
    first = sign_in(browser)
    spend(first["user"]["id"], 50_000)
    assert browser.post("/api/auth/logout").json() == {"ok": True}
    advance(monkeypatch, 30)
    assert sign_in(browser) == {"user": first["user"], "created": False}
    enter(browser)
    assert balance(browser) == "28,150.32"


def test_anonymous_requests_require_login_except_logout(browser):
    assert_login_required(browser.get("/api/accounts"))
    assert_login_required(browser.get("/api/me"))
    assert_login_required(browser.post("/api/me/reset"))
    assert_login_required(browser.post("/api/auth/entry-face", json={"value": "face-ok:entry"}))
    assert browser.post("/api/auth/logout").json() == {"ok": True}


def test_logout_revokes_all_old_sessions_and_spares_next_login(browser, monkeypatch):
    sign_in(browser)
    first = browser.cookies.get(COOKIE)
    advance(monkeypatch, 30)
    later = time.time() + 30
    monkeypatch.setattr(time, "time", lambda: later)
    sign_in(browser)
    second = browser.cookies.get(COOKIE)
    assert second != first
    assert browser.post("/api/auth/logout").json() == {"ok": True}
    assert COOKIE not in browser.cookies
    for stale in (first, second):
        assert_login_required(browser.get("/api/me", headers={"Cookie": f"{COOKIE}={stale}"}))
    advance(monkeypatch, 30)
    sign_in(browser)
    current = browser.cookies.get(COOKIE)
    assert browser.post("/api/auth/logout", headers={"Cookie": f"{COOKIE}={first}"}).json() == {"ok": True}
    # 旧设备发来的退出请求只清除该设备上的 cookie。
    assert browser.get("/api/me", headers={"Cookie": f"{COOKIE}={current}"}).status_code == 200


def test_forged_and_modified_cookies_are_rejected(browser):
    sign_in(browser)
    token = browser.cookies.get(COOKIE)
    for bad in ("forged", token + "x"):
        assert_login_required(browser.get("/api/me", headers={"Cookie": f"{COOKIE}={bad}"}))


def test_capacity_rejects_new_phone_and_admits_existing_phone(browser, monkeypatch):
    monkeypatch.setenv("MAX_DEMO_USERS", "1")
    get_settings.cache_clear()
    first = sign_in(browser)
    response = submit(browser, get_code(browser, B), B)
    assert response.status_code == 403 and response.json() == {"detail": "体验名额已满"}
    assert "set-cookie" not in response.headers
    with new_session() as db:
        assert db.scalar(select(func.count(User.id)).where(User.phone_hash.is_not(None))) == 1
        log = db.scalars(select(AuditLog).where(AuditLog.event_type == "login_failed")).one()
        assert log.payload == {"phone_tail": "5678", "reason": "体验名额已满"}
    advance(monkeypatch, 30)
    assert sign_in(browser) == {"user": first["user"], "created": False}


@pytest.mark.parametrize(("second_phone", "rejected_status"), [(A, 401), (B, 403)])
def test_concurrent_logins_consume_code_and_last_slot_once(browser, monkeypatch, second_phone, rejected_status):
    monkeypatch.setenv("MAX_DEMO_USERS", "1")
    get_settings.cache_clear()
    first_code = get_code(browser, A)
    second_code = first_code if second_phone == A else get_code(browser, second_phone)
    ready = Barrier(2)

    def request_login(phone, code):
        device = TestClient(browser.app)
        try:
            ready.wait(timeout=10)
            return submit(device, code, phone).status_code
        finally:
            device.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(request_login, A, first_code), pool.submit(request_login, second_phone, second_code)]
        assert sorted(attempt.result() for attempt in attempts) == [200, rejected_status]
    with new_session() as db:
        assert db.scalar(select(func.count(User.id)).where(User.phone_hash.is_not(None))) == 1


def test_personal_reset_preserves_sessions_and_only_revokes_own_entry(browser):
    a = sign_in(browser)["user"]
    old_entry = enter(browser)["token"]
    b_browser = TestClient(browser.app)
    try:
        b = sign_in(b_browser, B)["user"]
        enter(b_browser)
        spend(a["id"], 50_000)
        spend(b["id"], 20_000)
        assert balance(browser) == "28,150.32"
        with new_session() as db:
            db.delete(db.get(WealthProduct, PRODUCTS[-1].code))  # 模拟旧演示库缺产品
            db.add_all([ImBinding(channel="wecom", external_id="test-wecom", user_id=a["id"]),
                        ImBinding(channel="wechat_mp", external_id="test-mp", user_id=a["id"])])
            db.commit()
            session_ver, entry_ver = db.execute(select(User.session_ver, User.entry_ver).where(User.id == a["id"])).one()
            logs = db.execute(select(AuditLog.id, AuditLog.hash).order_by(AuditLog.id)).all()
        del browser.headers["X-Entry-Token"]
        response = browser.post("/api/me/reset")
        assert response.status_code == 200 and response.json() == {"ok": True}
        assert browser.get("/api/me").json()["user"] == a
        rejected = browser.get("/api/accounts", headers={"X-Entry-Token": old_entry})
        assert rejected.status_code == 401 and rejected.headers["X-Entry-Required"] == "1"
        assert rejected.json()["detail"] == "演示数据已重置，请重新完成人脸验证"
        enter(browser)
        assert balance(browser) == "28,650.32" and balance(b_browser) == "28,450.32"
        assert len(browser.get("/api/wealth/products").json()["items"]) == len(PRODUCTS)
        with new_session() as db:
            _assert_legacy_snapshot(_snapshot(db, a["id"]))
            assert db.execute(select(User.session_ver, User.entry_ver).where(User.id == a["id"])).one() == (
                session_ver, entry_ver + 1
            )
            assert db.execute(select(ImBinding.channel, ImBinding.external_id, ImBinding.user_id)
                              .order_by(ImBinding.channel)).all() == [
                ("wechat_mp", "test-mp", a["id"]), ("wecom", "test-wecom", a["id"])
            ]
            assert db.execute(select(AuditLog.id, AuditLog.hash).order_by(AuditLog.id).limit(len(logs))).all() == logs
            assert db.scalars(select(AuditLog.payload).where(AuditLog.event_type == "account_reset")).one() == {"user_id": a["id"]}
            assert audit.verify(db)["ok"]
    finally:
        b_browser.close()


def test_seed_generation_releases_write_lock_for_login_and_reset(browser, monkeypatch, tmp_path):
    generate = login.seed._generate_user_seed
    probes = []

    def probe(*args):
        with closing(sqlite3.connect(tmp_path / "test.db", timeout=0, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            probes.append(True)
            other.rollback()
        return generate(*args)

    monkeypatch.setattr(login.seed, "_generate_user_seed", probe)
    assert sign_in(browser)["created"]
    assert browser.post("/api/me/reset").status_code == 200
    assert len(probes) == 2


def test_revoked_session_rejected_before_reset_generation(browser, monkeypatch):
    sign_in(browser)
    old_cookie = browser.cookies.get(COOKIE)
    assert browser.post("/api/auth/logout").status_code == 200
    browser.cookies.set(COOKIE, old_cookie)
    monkeypatch.setattr(login.seed, "prepare_user_seed", lambda db: pytest.fail("已撤销的会话仍在生成种子"))
    assert_login_required(browser.post("/api/me/reset"))


def test_logout_during_reset_generation_prevents_write(browser, monkeypatch):
    sign_in(browser)
    original = login.seed.prepare_user_seed

    def revoke_during_generation(db):
        assert browser.post("/api/auth/logout").status_code == 200
        return original(db)

    monkeypatch.setattr(login.seed, "prepare_user_seed", revoke_during_generation)
    assert_login_required(browser.post("/api/me/reset"))
    with new_session() as db:
        assert db.scalar(select(AuditLog.id).where(AuditLog.event_type == "account_reset")) is None


def test_reset_failure_rolls_back_data_entry_version_and_audit(browser, monkeypatch):
    uid = sign_in(browser)["user"]["id"]
    spend(uid, 50_000)
    with new_session() as db:
        before = _snapshot(db, uid)
        entry_ver = db.get(User, uid).entry_ver
        logs = db.execute(select(AuditLog.id, AuditLog.hash).order_by(AuditLog.id)).all()

    record = audit.record

    def fail(db, trace_id, event_type, payload):
        assert event_type == "account_reset"
        record(db, trace_id, event_type, payload)
        raise RuntimeError("重置提交失败")

    with monkeypatch.context() as patch:
        patch.setattr(audit, "record", fail)
        with pytest.raises(RuntimeError, match="重置提交失败"):
            browser.post("/api/me/reset")
    with new_session() as db:
        assert _snapshot(db, uid) == before
        assert db.get(User, uid).entry_ver == entry_ver
        assert db.execute(select(AuditLog.id, AuditLog.hash).order_by(AuditLog.id)).all() == logs


def test_seed_failure_rolls_back_account_and_code(browser, monkeypatch):
    code = get_code(browser)

    def fail(db, user_id, prepared):
        db.add(Account(user_id=user_id, kind="debit", name="测试账户", card_tail="0000", balance_fen=0))
        db.flush()
        raise RuntimeError("种子数据生成失败")

    with monkeypatch.context() as patch:
        patch.setattr(login.seed, "seed_user", fail)
        with pytest.raises(RuntimeError, match="种子数据生成失败"):
            submit(browser, code)
    with new_session() as db:
        assert db.scalar(select(User).where(User.phone_hash.is_not(None))) is None
        assert db.scalar(select(Account).where(Account.name == "测试账户")) is None
    assert submit(browser, code).json()["created"] is True


def test_demo_me_shows_seed_user_without_cookie(client):
    assert client.get("/api/me").json() == {
        "user": {"id": 1, "display_name": "李明", "phone_tail": None}, "auth_mode": "demo",
    }


def test_transfer_by_a_leaves_b_unchanged_and_b_cannot_touch_a_action(browser):
    """账号 A、B 各自登录：A 转账 500 元成功后，B 的余额和流水不变；B 拿 A 的确认卡编号确认被拒并审计。"""
    from .conftest import confirm, say

    a = sign_in(browser)["user"]
    enter(browser)
    b_browser = TestClient(browser.app)
    try:
        b = sign_in(b_browser, B)["user"]
        enter(b_browser)

        def txn_count(user_id):
            with new_session() as db:
                return db.scalar(select(func.count(Transaction.id)).join(Account).where(Account.user_id == user_id))

        b_txns = txn_count(b["id"])
        card = say(browser, "给我妈转500")["cards"][0]
        assert card["type"] == "confirm"
        foreign = b_browser.post(f"/api/actions/{card['action_id']}/confirm", json={"digest": card["digest"]})
        assert foreign.status_code == 404 and "王" not in foreign.text
        with new_session() as db:
            denied = db.scalars(select(AuditLog.payload).where(AuditLog.event_type == "access_denied")).all()
            assert {"user_id": b["id"], "resource_type": "pending_actions", "resource_id": card["action_id"]} in denied
        assert confirm(browser, card).json()["status"] == "succeeded"
        assert balance(browser) == "28,150.32"
        assert balance(b_browser) == "28,650.32" and txn_count(b["id"]) == b_txns
        assert txn_count(a["id"]) == b_txns + 1
    finally:
        b_browser.close()


def test_malformed_cookies_and_entry_tokens_are_treated_as_logged_out(browser):
    """坏 cookie（非 ASCII、超长、嵌套过深）一律按未登录 401，坏进入凭证按未核身 401，都不是 500。"""
    import base64

    from app.auth import entry, session

    deep = base64.urlsafe_b64encode(b"[" * 50_000 + b"]" * 50_000).decode().rstrip("=")
    sig = "A" * 43
    for bad in ("签名." + sig, "eyJ1aWQiOjF9." + "签" * 43, f"{deep}.{sig}", "a.b.c", ""):
        assert session.decode(bad) is None
        with new_session() as db, pytest.raises(entry.EntryError):
            entry.check(db, bad, 1)
    # 签名正确但载荷超长、嵌套很深：载荷长度上限先挡住，解析时的 RecursionError 也会按未登录处理
    nested = base64.urlsafe_b64encode(b"[" * 200 + b"]" * 200).decode().rstrip("=")
    assert session.decode(f"{nested}.{session._sign(nested.encode())}") is None
    raw = f"{COOKIE}=签名.{sig}".encode()
    assert_login_required(browser.get("/api/me", headers={"Cookie": raw}))
    sign_in(browser)
    response = browser.get("/api/accounts", headers={"X-Entry-Token": "签名.签名".encode()})
    assert response.status_code == 401 and response.headers["X-Entry-Required"] == "1"


def test_reused_user_id_after_restore_rejects_old_cookie(browser):
    """数据库从备份恢复后，同一个用户编号被新账号复用：旧会话的版本对不上新账号，按未登录处理。"""
    from app.models import new_session_ver

    uid = sign_in(browser)["user"]["id"]
    old = browser.cookies.get(COOKIE)
    with new_session() as db:
        user = db.get(User, uid)
        assert 0 < user.session_ver < 2**53
        # 模拟恢复后编号被另一个手机号的新账号占用：建用户时会话版本重新取随机数
        user.phone_hash, user.phone_tail, user.session_ver = "f" * 64, "9999", new_session_ver(user.session_ver)
        db.commit()
    assert_login_required(browser.get("/api/me", headers={"Cookie": f"{COOKIE}={old}"}))


def test_rotating_session_secret_revokes_sessions_and_keeps_accounts(browser, monkeypatch):
    """恢复数据库后轮换 SESSION_SECRET：所有旧会话作废，手机号仍然登录回原账号。"""
    first = sign_in(browser)["user"]
    old = browser.cookies.get(COOKIE)
    monkeypatch.setenv("SESSION_SECRET", "rotated-session-secret-0123456789")
    get_settings.cache_clear()
    assert_login_required(browser.get("/api/me", headers={"Cookie": f"{COOKIE}={old}"}))
    advance(monkeypatch, 31)
    again = sign_in(browser)
    assert again["created"] is False and again["user"] == first
    assert browser.get("/api/me").status_code == 200


def test_logout_changes_session_ver_to_new_random_value(browser):
    uid = sign_in(browser)["user"]["id"]
    with new_session() as db:
        before = db.get(User, uid).session_ver
    assert browser.post("/api/auth/logout").json() == {"ok": True}
    with new_session() as db:
        after = db.get(User, uid).session_ver
    assert after != before and 0 < after < 2**53
