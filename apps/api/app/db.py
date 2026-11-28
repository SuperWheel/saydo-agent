"""数据库连接。默认 SQLite（本地开发），DATABASE_URL 换成 PostgreSQL 即可切换。"""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import QueuePool


class Base(DeclarativeBase):
    pass


def is_database_locked(exc: Exception) -> bool:
    return isinstance(exc, OperationalError) and "database is locked" in str(exc.orig).lower()


class ReadSession(Session):
    """查询接口使用的只读会话。"""


@event.listens_for(ReadSession, "before_flush")
def _reject_changes(db, _context, _instances):
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("只读会话禁止写入")


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_read_session_factory: sessionmaker[ReadSession] | None = None


def init_engine(url: str) -> Engine:
    global _engine, _session_factory, _read_session_factory
    target = make_url(url)
    sqlite = target.get_backend_name() == "sqlite"
    options = {}
    if sqlite:
        options["connect_args"] = {"check_same_thread": False, "timeout": 5}
        if target.database in (None, "", ":memory:"):
            # 两个池仍须看到同一个内存库；每次初始化使用独立名字。
            target = target.set(database=f"file:saydo-{uuid4().hex}").update_query_dict(
                {"mode": "memory", "cache": "shared", "uri": "true"})
            options["poolclass"] = QueuePool
        elif not target.database.startswith("file:"):
            Path(target.database).parent.mkdir(parents=True, exist_ok=True)

    # 各自建池：写连接都在等 BEGIN IMMEDIATE 时，读请求仍有自己的连接可借。
    engine = create_engine(target, **options)
    read_engine = create_engine(target, execution_options={"postgresql_readonly": True}, **options)
    if sqlite:
        for bind, read_only in ((engine, False), (read_engine, True)):
            _configure_sqlite(bind, read_only)

    _engine = engine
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
            conn.execute("PRAGMA journal_mode=WAL").close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        # SQLite 没有 SELECT ... FOR UPDATE，写事务开头拿锁才能保证额度预占串行。
        conn.exec_driver_sql("BEGIN" if read_only else "BEGIN IMMEDIATE")


def get_engine() -> Engine:
    assert _engine is not None, "init_engine() 尚未调用"
    return _engine


def new_session() -> Session:
    assert _session_factory is not None, "init_engine() 尚未调用"
    return _session_factory()


def get_db() -> Iterator[Session]:
    with new_session() as db:
        yield db


def new_read_session() -> ReadSession:
    assert _read_session_factory is not None, "init_engine() 尚未调用"
    return _read_session_factory()


def get_read_db() -> Iterator[Session]:
    with new_read_session() as db:
        yield db
