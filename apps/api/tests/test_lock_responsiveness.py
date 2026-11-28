"""真实 SQLite 文件库上的锁竞争、跨日补账和读写事务回归。"""

import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import timedelta
from threading import Barrier, Event
from time import monotonic, sleep

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import OperationalError

from app import clock, main
from app.core_mock.ledger import post
from app.db import get_engine, get_read_db, new_session
from app.models import Account, LimitCounter, PendingAction, User
from app.tools import REGISTRY

from .conftest import _make_client, enter, say
from .test_account_session import sign_in
from .test_plan import card, fast_forward, op, plan_of


@contextmanager
def write_lock():
    with closing(sqlite3.connect(get_engine().url.database)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        yield writer


@contextmanager
def transaction_starts():
    statements = []
    engine = get_engine()

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("BEGIN"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def test_boot_reads_during_three_second_write(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "session")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("APP_H5_URL", "http://testserver")
    with _make_client(tmp_path, monkeypatch, llm=False) as client:
        user_id = sign_in(client)["user"]["id"]
        assert user_id != 1
        enter(client)
        accounts = client.get("/api/accounts").json()
        assert accounts
        locked = Event()

        def slow_writer():
            with write_lock() as writer:
                writer.execute("UPDATE users SET name = ? WHERE id = 1", ("持锁账号",))
                locked.set()
                sleep(3)

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer_done = pool.submit(slow_writer)
            assert locked.wait(2)
            for path in ("/api/health", "/api/me", "/api/accounts"):
                start = monotonic()
                response = client.get(path)
                elapsed = monotonic() - start
                print(f"{path} {response.status_code} {elapsed * 1000:.2f} ms")
                assert response.status_code == 200 and elapsed < 1
                assert not writer_done.done()
                if path == "/api/me":
                    assert response.json()["user"]["id"] == user_id
                elif path == "/api/accounts":
                    assert response.json() == accounts
            # 五秒内释放，等待中的写请求照常完成。
            assert client.post("/api/auth/entry-face", json={"value": "face-ok:entry"}).status_code == 200
            writer_done.result()


def test_calendar_checks_once_per_day(client, monkeypatch):
    started, release = Event(), Event()
    catch_up = main.catch_up

    def paused_check(db):
        started.set()
        assert release.wait(3)
        return catch_up(db)

    monkeypatch.setattr(main, "catch_up", paused_check)
    with transaction_starts() as starts:
        assert client.get("/api/health").status_code == 200
        assert starts == []
        clock.travel(timedelta(days=1))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(client.get, "/api/health")
            try:
                assert started.wait(2)
                second = pool.submit(client.get, "/api/health")
                # 公众号前缀绕过补账，与补账共用的事件循环仍能即时应答。
                assert client.get("/wx/unknown").status_code == 404
            finally:
                release.set()
            assert first.result().status_code == second.result().status_code == 200
        assert client.get("/api/health").status_code == 200
        assert starts == ["BEGIN IMMEDIATE"]


def test_lock_timeout_returns_503(client):
    with write_lock():
        start = monotonic()
        response = client.post("/api/auth/entry-face", json={"value": "face-ok:entry"})
        elapsed = monotonic() - start
    print(f"写锁超时 {response.status_code} {elapsed:.3f} s")
    assert 5 <= elapsed < 8
    assert response.status_code == 503
    assert response.json() == {"detail": "服务繁忙，请稍后重试"}


def test_calendar_retries_after_lock_timeout(client, monkeypatch):
    clock.travel(timedelta(days=1))

    with monkeypatch.context() as patch:
        patch.setattr(main, "catch_up", raise_lock_timeout)
        response = client.get("/api/health")
        assert response.status_code == 503
        assert response.json() == {"detail": "服务繁忙，请稍后重试"}
    with transaction_starts() as starts:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health").status_code == 200
        assert starts == ["BEGIN IMMEDIATE"]


def raise_lock_timeout(*args, **kwargs):
    raise OperationalError("BEGIN IMMEDIATE", (), sqlite3.OperationalError("database is locked"))


def test_due_plan_resumes_after_tool_lock_timeout(client, monkeypatch):
    request = say(client, "下周五给我爸买个充电宝，500以内")
    plan = plan_of(op(client, request["session_id"], plan_of(request), "confirm"))
    with monkeypatch.context() as patch:
        quote = REGISTRY["merchant.quote"]
        patch.setitem(REGISTRY, quote.name, replace(quote, fn=raise_lock_timeout))
        response = client.post("/dev/fast-forward", json={"to": plan["due_at"]})
        assert response.status_code == 503
        assert response.json() == {"detail": "服务繁忙，请稍后重试"}
    # 再扫同一时刻，询价继续，原计划能正常出付款确认卡。
    assert card(fast_forward(client, plan["due_at"])[0])["type"] == "confirm"


def test_read_routes_use_one_deferred_transaction(client):
    paths = [
        "/api/me", "/api/accounts", "/api/bill/txns?start=2026-10-01&end=2026-10-30",
        "/api/wealth/products/WM02", "/api/link/unknown", "/admin/audit", "/admin/ledger/check",
        "/admin/actions", "/admin/traces", "/admin/risk-events",
    ]
    for path in paths:
        with transaction_starts() as starts:
            assert client.get(path).status_code == 200, path
            assert starts == ["BEGIN"], path


@pytest.mark.parametrize("change", ["new", "dirty", "deleted"])
def test_read_session_rejects_flush(client, change):
    with closing(get_read_db()) as sessions:
        db = next(sessions)
        user = db.get(User, 1)
        if change == "new":
            db.add(User(name="测试", phone_masked="***"))
        elif change == "dirty":
            user.name = "测试"
        else:
            db.delete(user)
        with pytest.raises(RuntimeError, match="只读会话禁止写入"):
            db.flush()


def test_read_session_rejects_direct_update(client):
    with closing(get_read_db()) as sessions:
        with pytest.raises(OperationalError, match="readonly"):
            next(sessions).execute(update(User).values(name="测试"))
    with new_session() as db:
        db.get(User, 1).name = "测试"
        db.commit()


def test_concurrent_transfer_reservations_stay_within_daily_limit(client):
    with new_session() as db:
        post(db, account=db.get(Account, 1), direction="in", amount_fen=6_000_000,
             counterparty="测试入账", contra_code="CLEARING:测试")
        db.commit()
    ready = Barrier(2)

    def reserve(payee):
        ready.wait(timeout=3)
        return say(client, f"给我{payee}转30000")["cards"][0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        cards = list(pool.map(reserve, ("妈", "妹")))
    assert Counter(card["type"] for card in cards) == {"confirm": 1, "notice": 1}
    assert "限额" in next(card["text"] for card in cards if card["type"] == "notice")
    with new_session() as db:
        reserved = db.scalar(select(func.sum(PendingAction.reserved_fen)).where(PendingAction.user_id == 1))
        counter = db.get(LimitCounter, (1, clock.now().date()))
        assert reserved == counter.reserved_fen == 3_000_000
