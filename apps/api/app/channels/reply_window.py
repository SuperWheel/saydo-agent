"""按消息键共享同步任务，在重试窗口内等待回复。

登记表保存在单个进程的内存里，部署必须使用单个 worker。使用多个 worker 时，重试可能落到
另一个进程，同一条消息就会被处理两次。进程重启会丢失进行中的记录，最坏情况下同一条只读
消息会被处理两次。写操作在 IM 渠道已被降权，不会重复执行。
"""

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass


@dataclass
class _Entry[T]:
    work: Future[T]
    created_at: float
    attempts: int = 0
    late: Future[T] | None = None


async def _wait[T](future: Future[T], timeout: float | None = None) -> None:
    # 每个请求只等待完成信号。请求超时或取消后，任务仍可继续，异常留给取结果的请求。
    finished = asyncio.gather(asyncio.wrap_future(future), return_exceptions=True)
    await asyncio.wait({finished}, timeout=timeout)


def _publish_late[T](on_late: Callable[[], T], late: Future[T]) -> None:
    # 在线程里发布结果，即使发起兜底的请求已断开，其他请求也能拿到同一结果或异常。
    try:
        late.set_result(on_late())
    except BaseException as exc:
        late.set_exception(exc)


class ReplyWindow[T]:
    """同一个消息键在登记期间只提交一次任务，各次请求共享结果。

    登记表在单个进程的内存里，部署必须使用单个 worker。多 worker 时重试可能落到另一个
    进程，导致同一条消息被处理两次。进程重启会丢失进行中的记录，最坏情况下同一条只读
    消息会被处理两次。写操作在 IM 渠道已被降权，不会重复执行。
    """

    def __init__(
        self, *, wait_s: float = 4.5, hang_s: float = 14.0, ttl_s: float = 300.0,
        max_attempts: int = 3, executor: Executor | None = None, max_workers: int = 4,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._wait_s = wait_s
        self._hang_s = hang_s
        self._ttl_s = ttl_s
        self._max_attempts = max_attempts
        self._executor = executor if executor is not None else ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="wx-reply"
        )
        self._clock = clock
        self._entries: dict[str, _Entry[T]] = {}
        self._lock = threading.Lock()

    async def reply(self, key: str, work: Callable[[], T], *, on_late: Callable[[], T]) -> T | None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        with self._lock:
            now = self._clock()
            expired = [k for k, e in self._entries.items()
                       if now - e.created_at > self._ttl_s and e.work.done()]
            for k in expired:
                del self._entries[k]
            entry = self._entries.get(key)
            if entry is None:
                entry = _Entry(self._executor.submit(work), now)
                self._entries[key] = entry
            entry.attempts += 1
            last_attempt = entry.attempts >= self._max_attempts

        # 前几次请求在短等待结束后仍要挂起，可以直接等到本次调用的总期限。
        timeout = self._wait_s if last_attempt else self._hang_s
        if not entry.work.done():
            await _wait(entry.work, max(0.0, started + timeout - loop.time()))
        with self._lock:
            if entry.work.done():
                return entry.work.result()
            if not last_attempt:
                return None
            late = entry.late
            if late is None:
                entry.late = late = Future()
                publish = True
            else:
                publish = False

        if publish:
            await asyncio.shield(asyncio.to_thread(_publish_late, on_late, late))
        else:
            await _wait(late)
        return late.result()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"entries": len(self._entries)}

    def clear(self) -> None:
        """清空测试用的登记表，已提交的任务会继续执行。"""
        with self._lock:
            self._entries.clear()
