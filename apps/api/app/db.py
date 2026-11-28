"""数据库连接。默认 SQLite（本地开发），DATABASE_URL 换成 PostgreSQL 即可切换。"""

import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import anyio
from fastapi import Depends, HTTPException, Request
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import QueuePool


class Base(DeclarativeBase):
    pass


WRITE_TIMEOUT = 5
# 默认写池总容量 15，留一个连接给补账。等候名额的请求不占 AnyIO 的工作线程。
HTTP_WRITE_SLOTS = 14
BUSY_DETAIL = "服务繁忙，请稍后重试"
_write_deadline: ContextVar[float | None] = ContextVar("write_deadline", default=None)
_http_write: ContextVar[bool] = ContextVar("http_write", default=False)


def is_database_busy(exc: Exception) -> bool:
    return isinstance(exc, PoolTimeout) or is_database_locked(exc)


def is_database_locked(exc: Exception) -> bool:
    error = exc.orig if isinstance(exc, OperationalError) else exc
    if not isinstance(error, sqlite3.Error):
        return False
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and (code & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def remaining_write_wait() -> float:
    deadline = _write_deadline.get()
    return WRITE_TIMEOUT if deadline is None else max(0, deadline - monotonic())


@contextmanager
def write_wait_budget(*, background: bool = False, timeout: float | None = None):
    # HTTP 依赖复用请求期限；独立消息或结果回填从本次工作开始计时。
    deadline = None if background else _write_deadline.get()
    token = _write_deadline.set(deadline or monotonic() + (WRITE_TIMEOUT if timeout is None else timeout))
    mode = _http_write.set(not background)
    try:
        yield
    finally:
        _http_write.reset(mode)
        _write_deadline.reset(token)


async def admit_write(request: Request) -> AsyncIterator[None]:
    if get_engine().dialect.name != "sqlite":
        yield
        return
    if not hasattr(request.app.state, "write_slots"):
        request.app.state.write_slots = anyio.CapacityLimiter(HTTP_WRITE_SLOTS)
    slots = request.app.state.write_slots
    with write_wait_budget():
        try:
            with anyio.fail_after(remaining_write_wait()):
                await slots.acquire()
        except TimeoutError:
            raise HTTPException(503, BUSY_DETAIL) from None
        try:
            yield
        finally:
            slots.release()


class WritePool(QueuePool):
    """HTTP 满池立即报忙；后台只重试借连接，不重放可能已经提交的业务。"""

    def connect(self):
        if _http_write.get():
            return super().connect()
        deadline = monotonic() + remaining_write_wait()
        while True:
            try:
                return super().connect()
            except PoolTimeout:
                left = deadline - monotonic()
                if left <= 0:
                    raise
                sleep(min(0.1, left))


class ReadSession(Session):
    """查询接口使用的只读会话。"""


@event.listens_for(ReadSession, "before_flush")
def _reject_changes(db, _context, _instances):
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("只读会话禁止写入")


_engine: Engine | None = None
_read_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_read_session_factory: sessionmaker[ReadSession] | None = None


def init_engine(url: str) -> Engine:
    global _engine, _read_engine, _session_factory, _read_session_factory
    target = make_url(url)
    sqlite = target.get_backend_name() == "sqlite"
    options = {}
    if sqlite:
        options["connect_args"] = {"check_same_thread": False, "timeout": WRITE_TIMEOUT}
        options["poolclass"] = QueuePool
        if target.database in (None, "", ":memory:"):
            # 两个池仍须看到同一个内存库；每次初始化使用独立名字。
            target = target.set(database=f"file:saydo-{uuid4().hex}").update_query_dict(
                {"mode": "memory", "cache": "shared", "uri": "true"})
        elif not target.database.startswith("file:"):
            Path(target.database).parent.mkdir(parents=True, exist_ok=True)

    # 各自建池：写连接都在等 BEGIN IMMEDIATE 时，读请求仍有自己的连接可借。
    write_options = {**options, "poolclass": WritePool, "pool_timeout": 0} if sqlite else options
    engine = create_engine(target, **write_options)
    read_engine = create_engine(target, execution_options={"postgresql_readonly": True}, **options)
    if sqlite:
        for bind, read_only in ((engine, False), (read_engine, True)):
            _configure_sqlite(bind, read_only)

    _engine, _read_engine = engine, read_engine
    _session_factory = sessionmaker(engine, expire_on_commit=False)
    _read_session_factory = sessionmaker(read_engine, class_=ReadSession, expire_on_commit=False)
    return engine


def _configure_sqlite(engine: Engine, read_only: bool) -> None:
    @event.listens_for(engine, "connect")
    def _on_connect(conn, _record):
        conn.isolation_level = None
        conn.execute("PRAGMA foreign_keys=ON").close()
        if read_only:
            # WAL 是写引擎初始化的库级设置。读连接只需禁止写入（包括直接 SQL）。
            conn.execute("PRAGMA query_only=ON").close()
        else:
            conn.execute(f"PRAGMA busy_timeout={int(1000 * remaining_write_wait())}").close()
            conn.execute("PRAGMA journal_mode=WAL").close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        if not read_only:
            # 每次借用都按当前请求重新设置，排队用掉的时间不会再加到锁等待上。
            conn.exec_driver_sql(f"PRAGMA busy_timeout={int(1000 * remaining_write_wait())}")
        # SQLite 没有 SELECT ... FOR UPDATE，写事务开头拿锁才能保证额度预占串行。
        conn.exec_driver_sql("BEGIN" if read_only else "BEGIN IMMEDIATE")


def dispose_engines() -> None:
    global _engine, _read_engine, _session_factory, _read_session_factory
    for engine in (_engine, _read_engine):
        if engine is not None:
            engine.dispose()
    _engine = _read_engine = None
    _session_factory = _read_session_factory = None


def get_engine() -> Engine:
    assert _engine is not None, "init_engine() 尚未调用"
    return _engine


def new_session() -> Session:
    assert _session_factory is not None, "init_engine() 尚未调用"
    return _session_factory()


def get_db(_slot: None = Depends(admit_write)) -> Iterator[Session]:
    with new_session() as db:
        yield db


def new_read_session() -> ReadSession:
    assert _read_session_factory is not None, "init_engine() 尚未调用"
    return _read_session_factory()


def get_read_db() -> Iterator[Session]:
    with new_read_session() as db:
        yield db
