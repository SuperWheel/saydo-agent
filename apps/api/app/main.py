"""言行 SayDo Agent 后端入口。启动：uv run uvicorn app.main:app --reload"""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError
from starlette.concurrency import run_in_threadpool

from . import clock
from .channels import wechat_mp, wecom
from .config import get_settings
from .core_mock.seed import catch_up, seed
from .db import Base, init_engine, is_database_locked, new_session
from .knowledge import warm_embeddings
from .routes import admin, api, dev, public, read_api
from .routes.link import router as link_router
from .security.password_service import needs_secure_channel
from .tools import bank  # noqa: F401  注册银行工具
from .tools import bill  # noqa: F401  注册账单分析工具
from .tools import card  # noqa: F401  注册卡片工具
from .tools import automation  # noqa: F401  注册跨场景工具（心愿罐、订花订蛋糕、定时转账）
from .tools import wealth  # noqa: F401  注册理财工具
from .tools import subscription  # noqa: F401  注册订阅代扣工具
from .tools import bill_analysis  # noqa: F401  注册自由分析（沙箱）工具
from .tools import knowledge  # noqa: F401  注册知识问答工具


def _log_to_console() -> None:
    """saydo.* 的 INFO 日志打到控制台（企业微信连上、收到消息等）。uvicorn 只配了它自己的 logger。"""
    logger = logging.getLogger("saydo")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


def _schema_outdated(engine) -> bool:
    """本地演示库是旧版本建的（缺新加的列）：没有迁移脚本，启动时按种子重建，否则查到新列就报错。"""
    insp = inspect(engine)
    return any(insp.has_table(t.name) and {c.name for c in t.columns} - {c["name"] for c in insp.get_columns(t.name)}
               for t in Base.metadata.sorted_tables)


def create_app() -> FastAPI:
    _log_to_console()
    checked_day: date | None = None
    calendar_task: asyncio.Task | None = None

    def check_calendar() -> date:
        with new_session() as db:
            today = clock.now().date()
            catch_up(db)
            return today

    async def check_calendar_in_thread() -> None:
        nonlocal checked_day
        checked_day = await run_in_threadpool(check_calendar)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        engine = init_engine(get_settings().database_url)
        if _schema_outdated(engine):
            logging.getLogger("saydo").warning("演示库结构是旧版本的，按种子数据重建（等同「重置演示数据」）")
            Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with new_session() as db:
            seed(db)
        await check_calendar_in_thread()
        await wecom.restart(get_settings())  # 企业微信渠道（可选）：没配 BotID / Secret 就不启动
        warm_embeddings()  # 知识库向量通道（可选）：没配 EMBEDDING_PROVIDER 就什么都不做；配了在后台算条目向量
        yield
        await wecom.shutdown()

    app = FastAPI(title="言行 SayDo Agent", version="0.1.0-m0", lifespan=lifespan)

    @app.exception_handler(OperationalError)
    async def _operational_error(request: Request, exc: OperationalError):
        if is_database_locked(exc):
            return JSONResponse(status_code=503, content={"detail": "服务繁忙，请稍后重试"})
        raise exc

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/auth/challenges/"):
            return JSONResponse(status_code=422, content={"detail": "验证请求格式无效，请重新输入"})
        if request.url.path == "/api/chat" and isinstance(exc.body, dict):
            text = exc.body.get("text")
            if isinstance(text, str) and needs_secure_channel(text):
                return JSONResponse(status_code=422, content={"detail": "消息格式无效，请勿在聊天中输入密码或验证码"})
        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def _calendar(request: Request, call_next):
        nonlocal calendar_task
        # 公众号回调不在这里补：验签前不碰数据库，免得等 SQLite 写锁错过微信的 5 秒窗口；处理消息的工作线程会补
        if not request.url.path.startswith("/wx/"):
            while checked_day != clock.now().date():
                # 跨日的并发请求共用一次检查；单个请求断开不取消其他请求正在等的补账。
                if calendar_task is None or calendar_task.done():
                    calendar_task = asyncio.create_task(check_calendar_in_thread())
                try:
                    await asyncio.shield(calendar_task)
                except OperationalError as exc:
                    # 中间件位于 FastAPI 的异常处理层之外，复用路由的锁超时响应。
                    return await _operational_error(request, exc)
        return await call_next(request)

    app.include_router(public)
    app.include_router(link_router)
    app.include_router(wechat_mp.router)
    app.include_router(api)
    app.include_router(read_api)
    app.include_router(admin)
    if get_settings().dev_routes:
        app.include_router(dev)
    return app


app = create_app()
