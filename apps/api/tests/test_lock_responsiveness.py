"""真实 SQLite 文件库上的锁竞争、跨日补账和读写事务回归。"""

import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from datetime import timedelta
from threading import Barrier, Event, Lock
from time import monotonic, sleep

import pytest
from sqlalchemy import Engine, event, func, select, update
from sqlalchemy.exc import OperationalError

from app import calendar, clock, db as database, routes
from app.core_mock.ledger import post
from app.db import (BUSY_DETAIL, HTTP_WRITE_SLOTS, dispose_engines, get_engine, get_read_db, init_engine,
                    is_database_locked, new_read_session, new_session)
from app.models import Account, ChatSession, LimitCounter, PendingAction, TaskPlan, User
from app.flags import get_flag
from app.security import breaker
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

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("BEGIN"):
            statements.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_boot_reads_during_three_second_write(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "session")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("APP_H5_URL", "http://testserver")
    with _make_client(tmp_path, monkeypatch, llm=False) as client:
        user_id = sign_in(client)["user"]["id"]
        assert user_id != 1
        enter(client)
        with new_read_session() as reader:
            assert reader.connection().exec_driver_sql("PRAGMA journal_mode").scalar_one() == "wal"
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


def test_me_reads_when_all_write_connections_are_busy(client):
    engine = get_engine()
    # 文件型 SQLite 使用默认 QueuePool，5 个常驻连接加 10 个溢出连接。
    capacity = 15
    attempts = 0
    counter_lock = Lock()
    all_waiting = Event()

    def before_begin(conn, cursor, statement, parameters, context, executemany):
        nonlocal attempts
        if statement == "BEGIN IMMEDIATE":
            with counter_lock:
                attempts += 1
                if attempts == capacity - 1:
                    all_waiting.set()

    with ThreadPoolExecutor(max_workers=capacity - 1) as pool, new_session() as holder:
        holder.execute(update(User).where(User.id == 1).values(name="尚未提交"))
        event.listen(engine, "before_cursor_execute", before_begin)
        try:
            writers = [pool.submit(client.post, "/api/auth/entry-face", json={"value": "face-ok:entry"})
                       for _ in range(capacity - 1)]
            assert all_waiting.wait(3)
            assert engine.pool.checkedout() == capacity
            start = monotonic()
            me = client.get("/api/me")
            assert monotonic() - start < 1
            assert me.status_code == 200 and me.json()["user"]["display_name"] != "尚未提交"
            assert all(not writer.done() for writer in writers)
        finally:
            holder.rollback()
            event.remove(engine, "before_cursor_execute", before_begin)
        assert all(writer.result().status_code == 200 for writer in writers)


def test_boot_reads_stay_responsive_with_48_blocked_writers(client):
    count = 48  # 超过默认线程数 40
    slots = client.app.state.write_slots
    start_together = Barrier(count)

    def write():
        start_together.wait(timeout=5)
        start = monotonic()
        response = client.post("/api/auth/entry-face", json={"value": "face-ok:entry"})
        return response, monotonic() - start

    with ThreadPoolExecutor(max_workers=count) as pool, write_lock():
        writers = [pool.submit(write) for _ in range(count)]
        until = monotonic() + 3
        while client.portal.call(slots.statistics).tasks_waiting != count - HTTP_WRITE_SLOTS:
            assert monotonic() < until, "未观察到所有写请求进入准入队列"
            sleep(0.01)
        for path in ("/api/me", "/api/health"):
            start = monotonic()
            assert client.get(path).status_code == 200
            assert monotonic() - start < 1
        for writer in writers:
            response, elapsed = writer.result(timeout=7)
            assert response.status_code == 503 and response.json() == {"detail": BUSY_DETAIL}
            assert 4.8 <= elapsed < 6.5
    assert client.post("/api/auth/entry-face", json={"value": "face-ok:entry"}).status_code == 200


def test_write_queue_and_sqlite_lock_share_deadline(client, monkeypatch):
    monkeypatch.setattr(database, "WRITE_TIMEOUT", 2)
    slots = client.app.state.write_slots
    borrowers = [object() for _ in range(HTTP_WRITE_SLOTS)]
    with ThreadPoolExecutor(max_workers=1) as pool, write_lock():
        with ExitStack() as held:
            for borrower in borrowers:
                client.portal.call(slots.acquire_on_behalf_of, borrower)
                held.callback(client.portal.call, slots.release_on_behalf_of, borrower)
            start = monotonic()
            writer = pool.submit(client.post, "/api/auth/entry-face", json={"value": "face-ok:entry"})
            while not client.portal.call(slots.statistics).tasks_waiting:
                assert monotonic() - start < 1
                sleep(0.01)
            sleep(1)
        response = writer.result(timeout=3)
        assert response.status_code == 503 and response.json() == {"detail": BUSY_DETAIL}
        assert 1.9 <= monotonic() - start < 2.7


def test_full_write_pool_returns_busy_without_checkout_wait(client):
    engine = get_engine()
    with ExitStack() as held:
        for _ in range(15):
            held.enter_context(engine.connect())
        start = monotonic()
        response = client.post("/api/auth/entry-face", json={"value": "face-ok:entry"})
        assert monotonic() - start < 1
        assert response.status_code == 503 and response.json() == {"detail": BUSY_DETAIL}


def test_shared_memory_table_lock_returns_503(tmp_path, monkeypatch):
    with _make_client(tmp_path, monkeypatch, llm=False, database_url="sqlite:///:memory:") as client:
        with new_session() as holder:
            holder.execute(update(User).values(name="尚未提交"))
            with new_read_session() as reader, pytest.raises(OperationalError) as error:
                reader.get(User, 1)
            assert error.value.orig.sqlite_errorcode == sqlite3.SQLITE_LOCKED_SHAREDCACHE
            response = client.get("/api/me")
            assert response.status_code == 503 and response.json() == {"detail": BUSY_DETAIL}
        assert client.get("/api/me").status_code == 200


@pytest.mark.parametrize("code,busy", [(sqlite3.SQLITE_BUSY, True), (sqlite3.SQLITE_BUSY_SNAPSHOT, True),
                                      (sqlite3.SQLITE_LOCKED, True), (sqlite3.SQLITE_ERROR, False)])
def test_sqlite_busy_uses_primary_error_code(code, busy):
    error = sqlite3.OperationalError("测试错误")
    error.sqlite_errorcode = code
    assert is_database_locked(OperationalError("", (), error)) is busy


def test_dispose_engines_closes_both_pools(tmp_path):
    writer = init_engine(f"sqlite:///{tmp_path / 'dispose.db'}")
    closed = []
    try:
        with writer.connect(), new_read_session() as reader:
            reader.connection()
            for engine in (writer, reader.get_bind()):
                event.listen(engine, "close", lambda conn, record: closed.append(conn))
    finally:
        dispose_engines()
    assert len(set(closed)) == 2
    dispose_engines()
    assert len(closed) == 2


def test_cross_day_boot_reads_return_while_ledger_requests_wait(client, monkeypatch):
    started, release = Event(), Event()
    checks = []
    catch_up = calendar.catch_up

    def paused_check(db, today):
        checks.append(today)
        started.set()
        assert release.wait(5)
        return catch_up(db, today)

    monkeypatch.setattr(calendar, "catch_up", paused_check)
    clock.travel(timedelta(days=1))
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            # 健康检查即使是跨日首个请求，也会触发后台补账并立即返回。
            first = pool.submit(client.get, "/api/health")
            assert started.wait(2)
            assert first.result(timeout=1).status_code == 200
            ledger = pool.submit(client.get, "/api/accounts")
            another = pool.submit(client.get, "/admin/ledger/check")
            for path in ("/api/me", "/api/health", "/api/link/unknown", "/admin/audit"):
                start = monotonic()
                assert client.get(path).status_code == 200
                assert monotonic() - start < 1
            assert client.get("/wx/unknown").status_code == 404
            assert not ledger.done() and not another.done()
        finally:
            release.set()
        assert ledger.result().status_code == another.result().status_code == 200
    assert client.get("/api/accounts").status_code == 200
    assert checks == [clock.now().date()]


@pytest.mark.parametrize("path", ["/dev/time-travel", "/dev/fast-forward", "/dev/seed"])
def test_clock_routes_update_calendar_cache(client, path):
    if path == "/dev/seed":
        assert client.post("/dev/time-travel", json={"days": 3}).status_code == 200
    assert client.post(path, json={"days": 2}).status_code == 200
    # 账本查询会等待补账；整个请求只应有查询自身的读事务。
    with transaction_starts() as starts:
        assert client.get("/admin/ledger/check").status_code == 200
        assert starts == ["BEGIN"]


@pytest.mark.parametrize("path", ["/dev/time-travel", "/dev/fast-forward"])
@pytest.mark.parametrize("failure", ["write_lock", "catch_up"])
def test_failed_relative_travel_preserves_clock_for_retry(client, monkeypatch, path, failure):
    calendar_state = client.app.state.calendar
    before = clock.now()

    def fail_after_begin(db, target_day):
        assert db.in_transaction()
        assert clock.now() == before and target_day == (before + timedelta(days=1)).date()
        raise_lock_timeout()

    with ExitStack() as stack:
        if failure == "write_lock":
            monkeypatch.setattr(database, "WRITE_TIMEOUT", 0.1)
            stack.enter_context(write_lock())
        else:
            stack.enter_context(monkeypatch.context()).setattr(calendar, "catch_up", fail_after_begin)
        assert client.post(path, json={"days": 1}).status_code == 503
    assert clock.now() == before and calendar_state.checked_day == before.date()
    assert client.post(path, json={"days": 1}).status_code == 200
    assert clock.now() == before + timedelta(days=1) and calendar_state.checked_day == clock.now().date()


@pytest.mark.parametrize("fail", [False, True], ids=["commit", "rollback"])
def test_seed_rebuild_is_atomic_for_boot_reads(client, monkeypatch, fail):
    started, release = Event(), Event()
    original_seed = routes.seed
    with new_session() as db:
        db.get(User, 1).name = "重建前的用户"
        db.commit()

    def pause_before_inserts(db):
        assert db.scalar(select(User.id)) is None
        started.set()
        assert release.wait(5)
        if fail:
            raise_lock_timeout()
        original_seed(db)

    monkeypatch.setattr(routes, "seed", pause_before_inserts)
    with ThreadPoolExecutor(max_workers=1) as pool:
        rebuild = pool.submit(client.post, "/dev/seed")
        try:
            assert started.wait(3)
            start = monotonic()
            assert client.get("/api/me").json()["user"]["display_name"] == "重建前的用户"
            assert client.get("/api/health").status_code == 200
            assert monotonic() - start < 1
        finally:
            release.set()
        assert rebuild.result().status_code == (503 if fail else 200)
    assert client.get("/api/me").json()["user"]["display_name"] == ("重建前的用户" if fail else "李明")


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
        patch.setattr(calendar, "catch_up", raise_lock_timeout)
        for path in ("/api/health", "/api/me"):
            assert client.get(path).status_code == 200
        response = client.get("/api/accounts")
        assert response.status_code == 503
        assert response.json() == {"detail": "服务繁忙，请稍后重试"}
    with transaction_starts() as starts:
        assert client.get("/api/accounts").status_code == 200
        assert client.get("/api/accounts").status_code == 200
        assert starts == ["BEGIN IMMEDIATE", "BEGIN", "BEGIN"]


def raise_lock_timeout(*args, **kwargs):
    error = sqlite3.OperationalError("database is locked")
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
    raise OperationalError("BEGIN IMMEDIATE", (), error)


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


def test_due_balance_step_retries_after_real_pool_timeout(client, monkeypatch):
    now = clock.now()
    step = {"id": "s1", "tool": "account.balance", "args": {}, "depends_on": [], "at": "due",
            "title": "查余额", "kind": "read", "status": "pending"}
    with new_session() as db:
        db.add(ChatSession(id="S-pool", user_id=1))
        db.flush()
        db.add(TaskPlan(id="TP-pool", user_id=1, session_id="S-pool", goal="查询余额", source_text="查询余额",
                        source="rule", due_at=now, steps=[step], status="waiting"))
        db.commit()
    balance = REGISTRY["account.balance"]

    def saturated_balance(ctx):
        # 网关已经提交前一段事务，在余额查询实际取连接前占满写池。
        with ExitStack() as held:
            for _ in range(15):
                held.enter_context(get_engine().connect())
            assert get_engine().pool.checkedout() == 15
            return balance.fn(ctx)

    with monkeypatch.context() as patch:
        patch.setitem(REGISTRY, balance.name, replace(balance, fn=saturated_balance))
        patch.setattr(breaker, "tool_failed", lambda *a, **kw: pytest.fail("池超时被计入下游熔断"))
        response = client.post("/dev/fast-forward", json={"to": now.isoformat()})
        assert response.status_code == 503 and response.json() == {"detail": BUSY_DETAIL}
    with new_session() as db:
        assert db.get(TaskPlan, "TP-pool").steps[0]["status"] == "pending"
        assert not get_flag(db, "circuit:account.balance").get("last_error")
    assert client.post("/dev/fast-forward", json={"to": now.isoformat()}).status_code == 200
    with new_session() as db:
        assert db.get(TaskPlan, "TP-pool").steps[0]["status"] == "done"


@pytest.mark.parametrize("absolute", [True, False], ids=["absolute", "relative"])
def test_fast_forward_publishes_the_date_it_booked(client, monkeypatch, absolute):
    elapsed = timedelta()
    class TickingDateTime(clock.datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + elapsed

    monkeypatch.setattr(clock, "datetime", TickingDateTime)
    clock.travel(timedelta(hours=11, minutes=59, seconds=56))
    target = clock.now() + timedelta(days=1, seconds=3)
    booked = []
    real_check = calendar.catch_up

    def waiting_for_lock(conn, cursor, statement, params, context, many):
        nonlocal elapsed
        if statement == "BEGIN IMMEDIATE" and not elapsed:
            elapsed += timedelta(seconds=3)

    def slow_check(db, day):
        nonlocal elapsed
        booked.append(day)
        elapsed += timedelta(seconds=2)
        return real_check(db, day)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", waiting_for_lock)
    monkeypatch.setattr(calendar, "catch_up", slow_check)
    try:
        body = {"to": target.isoformat()} if absolute else {"days": 1}
        response = client.post("/dev/fast-forward", json=body)
    finally:
        event.remove(engine, "before_cursor_execute", waiting_for_lock)
    assert response.status_code == 200
    assert response.json()["now"] == target.isoformat() and clock.now() == target
    assert booked == [target.date()] and client.app.state.calendar.checked_day == target.date()
    assert client.get("/api/accounts").status_code == 200 and len(booked) == 1


def test_queued_absolute_fast_forward_cannot_rewind_clock(client, monkeypatch):
    cal = client.app.state.calendar
    later = clock.now().replace(month=12, day=3)
    earlier = later.replace(month=11, day=30)
    checking_later, second_arrived, release = Event(), Event(), Event()
    booked = []
    real_check, changing = calendar.catch_up, cal.changing

    def catch_up(db, day):
        booked.append(day)
        if day == later.date():
            checking_later.set()
            assert release.wait(3)
        return real_check(db, day)

    @contextmanager
    def changing_in_order():
        if checking_later.is_set():
            second_arrived.set()
        with changing():
            yield

    monkeypatch.setattr(calendar, "catch_up", catch_up)
    monkeypatch.setattr(cal, "changing", changing_in_order)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/dev/fast-forward", json={"to": later.isoformat()})
        try:
            assert checking_later.wait(2)
            second = pool.submit(client.post, "/dev/fast-forward", json={"to": earlier.isoformat()})
            assert second_arrived.wait(2)
        finally:
            release.set()
        for request in (first, second):
            response = request.result()
            assert response.status_code == 200 and response.json()["now"] == later.isoformat()
    assert clock.now() == later and cal.checked_day == later.date()
    assert booked == [later.date()]


@pytest.mark.parametrize("mode", ["zero", "past", "equal"])
def test_scan_only_fast_forward_preserves_fractional_offset(client, monkeypatch, mode):
    clock.travel(timedelta(microseconds=750_000))
    now, offset = clock.now(), clock._offset
    body = {"days": 0}
    if mode != "zero":
        body = {"to": (now - timedelta(days=int(mode == "past"))).isoformat()}
    scans = []
    from app.agent import planner

    def tick(db, *, user_id):
        scans.append(clock.now())
        return []

    monkeypatch.setattr(planner, "tick", tick)
    client.app.state.calendar.checked_day = None
    response = client.post("/dev/fast-forward", json=body)
    assert response.status_code == 200 and response.json()["now"] == now.isoformat()
    assert scans == [now] and client.app.state.calendar.checked_day == now.date()
    assert clock._offset == offset


def test_read_routes_use_one_deferred_transaction(client):
    routes = [
        ("GET", "/api/me"), ("GET", "/api/accounts"), ("GET", "/api/bill/txns?start=2026-10-01&end=2026-10-30"),
        ("GET", "/api/wealth/products/WM02"), ("GET", "/api/link/unknown"), ("GET", "/admin/audit"),
        ("POST", "/admin/audit/verify"), ("GET", "/admin/ledger/check"), ("GET", "/admin/actions"),
        ("GET", "/admin/traces"), ("GET", "/admin/risk-events"),
    ]
    for method, path in routes:
        with transaction_starts() as starts:
            assert client.request(method, path).status_code == 200, path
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
