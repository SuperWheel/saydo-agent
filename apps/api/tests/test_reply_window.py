import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from app.channels.reply_window import ReplyWindow


WAIT = 0.025
HANG = 0.10


def gated_work(gate, result="真实结果"):
    def work():
        assert gate.wait(3), "测试未按时放行后台任务"
        return result

    return Mock(side_effect=work)


def test_fast_work_reuses_result():
    window = ReplyWindow()
    work = Mock(return_value=object())
    on_late = Mock()
    for _ in range(2):
        assert asyncio.run(window.reply("消息", work, on_late=on_late)) is work.return_value
    work.assert_called_once_with()
    on_late.assert_not_called()
    window.clear()
    assert window.stats()["entries"] == 0


def test_sequential_retries_hang_then_fall_back_until_work_finishes():
    async def run():
        loop = asyncio.get_running_loop()
        window = ReplyWindow(wait_s=WAIT, hang_s=HANG)
        gate = threading.Event()
        work = gated_work(gate)
        on_late = Mock(return_value="查看结果")
        try:
            for _ in range(2):
                started = loop.time()
                assert await window.reply("消息", work, on_late=on_late) is None
                assert loop.time() - started >= HANG - 0.005
                on_late.assert_not_called()
            started = loop.time()
            assert await window.reply("消息", work, on_late=on_late) == "查看结果"
            assert loop.time() - started >= WAIT - 0.005
        finally:
            gate.set()
        assert await window.reply("消息", work, on_late=on_late) == "真实结果"
        work.assert_called_once_with()
        on_late.assert_called_once_with()

    asyncio.run(run())


def test_work_finishes_during_second_hang():
    async def run():
        window = ReplyWindow(wait_s=WAIT, hang_s=HANG)
        gate = threading.Event()
        work = gated_work(gate)
        on_late = Mock()
        try:
            assert await window.reply("消息", work, on_late=on_late) is None
            asyncio.get_running_loop().call_later(2 * WAIT, gate.set)
            assert await window.reply("消息", work, on_late=on_late) == "真实结果"
        finally:
            gate.set()
        work.assert_called_once_with()
        on_late.assert_not_called()

    asyncio.run(run())


def test_three_concurrent_requests_submit_once():
    async def run():
        gate = threading.Event()
        work = gated_work(gate)
        on_late = Mock()
        with ThreadPoolExecutor(max_workers=3) as pool:
            executor = Mock(wraps=pool)
            window = ReplyWindow(executor=executor)
            try:
                requests = asyncio.gather(*(window.reply("消息", work, on_late=on_late) for _ in range(3)))
                asyncio.get_running_loop().call_soon(gate.set)
                assert await requests == ["真实结果"] * 3
            finally:
                gate.set()
            executor.submit.assert_called_once_with(work)
        work.assert_called_once_with()
        on_late.assert_not_called()

    asyncio.run(run())


def test_overlapping_final_attempts_share_one_late_reply():
    async def run():
        loop = asyncio.get_running_loop()
        window = ReplyWindow(wait_s=WAIT, hang_s=HANG)
        gate = threading.Event()
        work = gated_work(gate)
        late_started = asyncio.Event()
        late_gate = threading.Event()
        result = object()

        def late():
            assert threading.current_thread() is not threading.main_thread()
            loop.call_soon_threadsafe(late_started.set)
            assert late_gate.wait(3)
            return result

        on_late = Mock(side_effect=late)
        try:
            for _ in range(2):
                assert await window.reply("消息", work, on_late=on_late) is None
            requests = asyncio.gather(*(window.reply("消息", work, on_late=on_late) for _ in range(2)))
            await asyncio.wait_for(late_started.wait(), timeout=1)
            loop.call_later(WAIT, late_gate.set)
            assert await requests == [result, result]
            assert await window.reply("消息", work, on_late=on_late) is result
        finally:
            late_gate.set()
            gate.set()
        on_late.assert_called_once_with()
        work.assert_called_once_with()

    asyncio.run(run())


def test_distinct_keys_can_finish_independently():
    async def run():
        window = ReplyWindow()
        gate = threading.Event()
        slow = gated_work(gate)
        fast = Mock(return_value="另一条结果")
        on_late = Mock()
        request = asyncio.create_task(window.reply("慢消息", slow, on_late=on_late))
        try:
            await asyncio.sleep(0)
            assert await window.reply("快消息", fast, on_late=on_late) == "另一条结果"
            assert not request.done()
        finally:
            gate.set()
        assert await request == "真实结果"
        assert window.stats()["entries"] == 2
        on_late.assert_not_called()

    asyncio.run(run())


def test_disconnected_request_does_not_cancel_queued_work():
    async def run():
        gate = threading.Event()
        work = Mock(return_value="真实结果")
        on_late = Mock()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(gate.wait, 3)
            window = ReplyWindow(executor=pool)
            request = asyncio.create_task(window.reply("消息", work, on_late=on_late))
            try:
                await asyncio.sleep(0)
                request.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await request
                work.assert_not_called()
            finally:
                gate.set()
            assert await window.reply("消息", work, on_late=on_late) == "真实结果"
        work.assert_called_once_with()
        on_late.assert_not_called()

    asyncio.run(run())


def test_work_exception_is_replayed():
    window = ReplyWindow()
    error = TimeoutError("任务本身超时")
    work = Mock(side_effect=error)
    on_late = Mock()
    for _ in range(2):
        with pytest.raises(TimeoutError) as raised:
            asyncio.run(window.reply("消息", work, on_late=on_late))
        assert raised.value is error
    work.assert_called_once_with()
    on_late.assert_not_called()


def test_ttl_prunes_finished_entries_and_preserves_pending_work():
    async def run():
        now = 0.0
        window = ReplyWindow(wait_s=WAIT, hang_s=HANG, ttl_s=10, clock=lambda: now)
        fast = Mock(side_effect=["首次", "重新处理"])
        gate = threading.Event()
        slow = gated_work(gate)
        on_late = Mock()
        try:
            assert await window.reply("快消息", fast, on_late=on_late) == "首次"
            assert await window.reply("慢消息", slow, on_late=on_late) is None
            assert window.stats()["entries"] == 2
            now = 11.0
            assert await window.reply("慢消息", slow, on_late=on_late) is None
            assert window.stats()["entries"] == 1
            assert await window.reply("快消息", fast, on_late=on_late) == "重新处理"
            assert window.stats()["entries"] == 2
        finally:
            gate.set()
        assert fast.call_count == 2
        slow.assert_called_once_with()
        on_late.assert_not_called()

    asyncio.run(run())


def test_shutdown_times_out_logs_and_keeps_admission_closed(caplog):
    async def run():
        gate = threading.Event()
        work = gated_work(gate)
        window = ReplyWindow(hang_s=0)
        try:
            assert await window.reply("已接单", work, on_late=Mock()) is None
            await asyncio.wait_for(window.shutdown(asyncio.get_running_loop().time() + 0.02), timeout=1)
            assert "公众号停服等候超时" in caplog.text
            rejected = Mock()
            assert await window.reply("新消息", rejected, on_late=Mock()) is None
            rejected.assert_not_called()
        finally:
            gate.set()
            await window.shutdown(asyncio.get_running_loop().time() + 2)
        work.assert_called_once_with()

    asyncio.run(run())


def test_ttl_keeps_pending_late_reply_until_shutdown():
    async def run():
        now = 0
        loop = asyncio.get_running_loop()
        window = ReplyWindow(wait_s=0, ttl_s=1, max_attempts=1, clock=lambda: now)
        work_gate, late_gate = threading.Event(), threading.Event()
        late_started = asyncio.Event()

        def late():
            loop.call_soon_threadsafe(late_started.set)
            assert late_gate.wait(3)
            return "兜底回复"

        work = gated_work(work_gate)
        request = asyncio.create_task(window.reply("消息", work, on_late=late))
        try:
            await asyncio.wait_for(late_started.wait(), 1)
            work_gate.set()
            await asyncio.wrap_future(window._entries["消息"].work)
            now = 2
            assert await window.reply("消息", work, on_late=late) == "真实结果"
            work.assert_called_once_with()
            closing = asyncio.create_task(window.shutdown(loop.time() + 2))
            await asyncio.sleep(0.02)
            assert not closing.done()
        finally:
            work_gate.set()
            late_gate.set()
        assert await request == "兜底回复"
        await closing

    asyncio.run(run())
