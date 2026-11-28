"""言行 SayDo Agent 后端入口。启动：uv run uvicorn app.main:app --reload"""

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
from starlette.concurrency import run_in_threadpool

from .calendar import Calendar
from .channels import wechat_mp, wecom
from .config import get_settings
from .core_mock.seed import seed
from .db import BUSY_DETAIL, Base, dispose_engines, init_engine, is_database_busy, new_session, write_wait_budget
from .knowledge import warm_embeddings
from .mcp_catalog.api import router as mcp_catalog_router
from .routes import admin, api, dev, entry_api, public, read_api
from .routes.link import router as link_router
from .scenes import api as scene_api, commerce, travel, utility
from .security.password_service import needs_secure_channel
from .tools import bank  # noqa: F401  注册银行工具
from .tools import bill  # noqa: F401  注册账单分析工具
from .tools import card  # noqa: F401  注册卡片工具
from .tools import automation  # noqa: F401  注册跨场景工具（心愿罐、订花订蛋糕、定时转账）
from .tools import wealth  # noqa: F401  注册理财工具
from .tools import subscription  # noqa: F401  注册订阅代扣工具
from .tools import bill_analysis  # noqa: F401  注册自由分析（沙箱）工具
from .tools import knowledge  # noqa: F401  注册知识问答工具
from .tools import travel as travel_tools  # noqa: F401  注册出行规划工具


CHANNEL_DRAIN_SECONDS = 10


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
    calendar = Calendar()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        engine = init_engine(get_settings().database_url)
        wechat_mp.startup()
        try:
            if _schema_outdated(engine):
                logging.getLogger("saydo").warning("演示库结构是旧版本的，按种子数据重建（等同「重置演示数据」）")
                Base.metadata.drop_all(engine)
            Base.metadata.create_all(engine)
            with new_session() as db:
                seed(db)
            await run_in_threadpool(calendar.check)
            wecom.restart(get_settings())  # 企业微信渠道（可选）：没配 BotID / Secret 就不启动
            warm_embeddings()  # 知识库向量通道（可选）：没配 EMBEDDING_PROVIDER 就什么都不做；配了在后台算条目向量
            yield
        finally:
            deadline = asyncio.get_running_loop().time() + CHANNEL_DRAIN_SECONDS
            mp_pending, wecom_pending = await asyncio.gather(wechat_mp.window().shutdown(deadline), wecom.shutdown(deadline))
            if mp_pending:
                await wechat_mp.persist_interrupted_results()
            pending = mp_pending + wecom_pending
            if calendar.task is not None:
                await asyncio.gather(calendar.task, return_exceptions=True)
            if pending:
                logging.getLogger("saydo").warning("渠道排空超时，仍有 %d 项在途任务，数据库连接保留至进程退出", pending)
            else:
                dispose_engines()

    app = FastAPI(title="言行 SayDo Agent", version="0.1.0-m0", lifespan=lifespan)
    app.state.calendar = calendar

    @app.exception_handler(sqlite3.OperationalError)
    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def _operational_error(request: Request, exc: Exception):
        if is_database_busy(exc):
            return JSONResponse(status_code=503, content={"detail": BUSY_DETAIL})
        raise exc

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/auth/challenges/"):
            return JSONResponse(status_code=422, content={"detail": "验证请求格式无效，请重新输入"})
        if request.url.path == "/api/chat" and isinstance(exc.body, dict):
            text = exc.body.get("text")
            if isinstance(text, str) and needs_secure_channel(text):
                return JSONResponse(status_code=422, content={"detail": "消息格式无效，请勿在聊天中输入密码或验证码"})
        if request.url.path.startswith(("/api/scene/", "/api/mcp/")):
            return JSONResponse(status_code=422, content={"detail": {"code": "INVALID_INPUT",
                                "message": "请检查业务参数及数据类型", "recoverable": False}})
        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def _calendar(request: Request, call_next):
        with write_wait_budget():
            # 微信验签前不碰库；改时钟的接口自行补账。其他请求触发检查，依赖账本的路由才等待。
            if not request.url.path.startswith("/wx/") and request.url.path not in (
                    "/dev/time-travel", "/dev/fast-forward", "/dev/seed"):
                request.state.calendar_task = calendar.start_if_due()
            return await call_next(request)

    app.include_router(public)
    app.include_router(link_router)
    app.include_router(wechat_mp.router)
    app.include_router(entry_api)
    app.include_router(api)
    app.include_router(read_api)
    app.include_router(mcp_catalog_router)
    for router in (scene_api.router, commerce.router, utility.router, travel.router):
        app.include_router(router)
    app.include_router(admin)
    if get_settings().dev_routes:
        app.include_router(dev)
    return app


app = create_app()
