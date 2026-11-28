"""数据库连接。默认 SQLite（本地开发），DATABASE_URL 换成 PostgreSQL 即可切换。"""

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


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
    is_sqlite = url.startswith("sqlite")
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 5} if is_sqlite else {})
    if is_sqlite:
        # SQLite 没有 SELECT ... FOR UPDATE。写事务在开头拿锁，保证额度预占串行。
        @event.listens_for(engine, "connect")
        def _on_connect(dbapi_conn, _record):
            dbapi_conn.isolation_level = None
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        @event.listens_for(engine, "begin")
        def _on_begin(conn):
            if conn.get_execution_options().get("read_only"):
                # 直接执行 SQL 不经过 ORM flush，也要在数据库层禁止写入。
                conn.exec_driver_sql("PRAGMA query_only=ON")
                conn.info["query_only"] = True
                conn.exec_driver_sql("BEGIN")
            else:
                conn.exec_driver_sql("BEGIN IMMEDIATE")

        @event.listens_for(engine, "checkin")
        def _on_checkin(dbapi_conn, record):
            if record.info.pop("query_only", False) and dbapi_conn is not None:
                dbapi_conn.execute("PRAGMA query_only=OFF").close()

    _engine = engine
    _session_factory = sessionmaker(engine, expire_on_commit=False)
    read_engine = engine.execution_options(read_only=True, postgresql_readonly=True)
    _read_session_factory = sessionmaker(read_engine, class_=ReadSession, expire_on_commit=False)
    return engine


def get_engine() -> Engine:
    assert _engine is not None, "init_engine() 尚未调用"
    return _engine


def new_session() -> Session:
    assert _session_factory is not None, "init_engine() 尚未调用"
    return _session_factory()


def get_db() -> Iterator[Session]:
    with new_session() as db:
        yield db


def get_read_db() -> Iterator[Session]:
    assert _read_session_factory is not None, "init_engine() 尚未调用"
    with _read_session_factory() as db:
        yield db
