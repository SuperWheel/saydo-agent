"""单工作进程的日历补账。请求、启动和演示时钟共用同一份已检查日期。"""

import asyncio
import logging
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from threading import Lock

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import clock
from .core_mock.seed import catch_up
from .db import BUSY_DETAIL, new_session, remaining_write_wait


class Calendar:
    def __init__(self):
        self.checked_day: date | None = None
        self.task: asyncio.Task | None = None
        # 工作线程先拿日历锁，再开写事务，避免快进与自然跨日重复补同一天。
        self.lock = Lock()

    @contextmanager
    def changing(self):
        if not self.lock.acquire(timeout=remaining_write_wait()):
            raise HTTPException(503, BUSY_DETAIL)
        try:
            yield
        finally:
            self.lock.release()

    def check_locked(self, db: Session, today: date) -> None:
        if self.checked_day != today:
            catch_up(db, today)
            self.checked_day = today

    def check(self) -> None:
        with self.changing(), new_session() as db:
            self.check_locked(db, clock.now().date())

    def advance_locked(self, db: Session, delta: timedelta) -> datetime:
        # 先拿写锁，按目标日期补账成功后才发布全局偏移。失败时同一增量可以直接重试。
        db.connection()
        self.check_locked(db, (clock.now() + delta).date())
        return clock.travel(delta)

    def start_if_due(self) -> asyncio.Task | None:
        # 只在事件循环中创建任务。同一日期的并发请求复用正在运行的任务。
        if self.checked_day == clock.now().date():
            return None
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(run_in_threadpool(self.check))
            self.task.add_done_callback(_report_error)
        return self.task


def _report_error(task: asyncio.Task) -> None:
    # 首个请求可能无需等待补账。即使没有等待者，也记录异常，下一请求会重试。
    if not task.cancelled() and (error := task.exception()) is not None:
        logging.getLogger("saydo").warning("日历补账失败", exc_info=error)


async def wait_for_calendar(request: Request) -> None:
    calendar = request.app.state.calendar
    task = request.state.calendar_task or calendar.start_if_due()
    while task is not None:
        await asyncio.shield(task)
        task = calendar.start_if_due()
