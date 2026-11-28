"""用临时 SQLite 文件库测量重置路由，运行 uv run python -m tests.benchmark_reset。"""

from datetime import datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from app import clock, config
from app.core_mock import seed
from app.db import Base, dispose_engines, init_engine, new_session
from app.routes import public


def main():
    with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
        path = Path(directory)
        with (patch.object(config, "ENV_FILE", path / "unused"),
              patch.object(clock, "now", lambda: datetime(2026, 11, 28, 12)),
              patch.object(seed, "now", lambda: clock.now()),
              patch.dict("os.environ", {"AUTH_MODE": "session", "DEMO_MODE": "true"})):
            engine = init_engine(f"sqlite:///{path / 'benchmark.db'}")
            try:
                measure(engine)
            finally:
                dispose_engines()
                config.get_settings.cache_clear()


def measure(engine):
    Base.metadata.create_all(engine)
    with new_session() as db:
        seed.seed(db)
    app = FastAPI()
    app.include_router(public)

    starts, holds, totals = [], [], []

    @event.listens_for(engine, "after_cursor_execute")
    def after_begin(conn, cursor, statement, parameters, context, executemany):
        if statement == "BEGIN IMMEDIATE":
            starts.append(perf_counter())

    do_commit = engine.dialect.do_commit

    def timed_commit(connection):
        do_commit(connection)
        holds.append(perf_counter() - starts[len(holds)])

    with TestClient(app) as client:
        phone = "13800001234"
        sms = client.post("/api/auth/sms", json={"phone": phone})
        code = sms.json()["demo_code"]
        assert client.post("/api/auth/login", json={"phone": phone, "code": code}).json()["created"]
        with patch.object(engine.dialect, "do_commit", timed_commit):
            for index in range(12):
                starts.clear()
                holds.clear()
                before = perf_counter()
                response = client.post("/api/me/reset")
                elapsed = perf_counter() - before
                assert response.status_code == 200, response.text
                assert len(starts) == len(holds) == 1
                if index >= 3:
                    totals.append((elapsed, holds[0]))

    total, lock = zip(*totals)
    for label, seconds in (("请求总耗时", total), ("写锁持有时长", lock)):
        print(f"{label}中位数 {median(seconds) * 1000:.2f} ms，"
              f"范围 {min(seconds) * 1000:.2f}–{max(seconds) * 1000:.2f} ms（{len(seconds)} 次）")


if __name__ == "__main__":
    main()
