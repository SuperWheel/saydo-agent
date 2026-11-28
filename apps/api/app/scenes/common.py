"""比赛模拟服务共用的本人引用、版本与逐笔许可。事务由办理入口统一提交。"""
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import clock
from ..db import Base
from ..models import User

MODULES = {
    "calendar": ("行程服务", "日历", ["午休点外卖", "出差"]),
    "map": ("行程服务", "地图", ["出差"]),
    "travel": ("行程服务", "出行", ["出差"]),
    "food": ("生活服务", "外卖", ["午休点外卖"]),
    "shop": ("生活服务", "网购", ["网购商品"]),
    "utility": ("生活服务", "公共支付", ["家庭水电"]),
}


def ref(prefix):
    return prefix + "-" + uuid4().hex


def iso(value=None):
    return (value or clock.now()).replace(tzinfo=clock.TZ).isoformat()


def with_ttl(data):
    """补上剩余秒数 expires_in_s：演示时钟和浏览器日期不同，前端按它倒计时（同确认卡）。

    按 expires_at 现算，只回给调用方，不存库，幂等重放时也是当下的剩余时间。"""
    if not data.get("expires_at"):
        return data
    deadline = datetime.fromisoformat(data["expires_at"])
    if deadline.tzinfo:
        deadline = deadline.astimezone(clock.TZ).replace(tzinfo=None)
    return {**data, "expires_in_s": max(0, int((deadline - clock.now()).total_seconds()))}


def fail(status, code, message, **extra):
    detail = {"code": code, "message": message, "recoverable": status == 409}
    raise HTTPException(status, detail | extra)


class Connection(Base):
    __tablename__ = "scene_connections"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    module: Mapped[str] = mapped_column(String(16), primary_key=True)
    connected: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)


class Quote(Base):
    __tablename__ = "scene_quotes"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires: Mapped[datetime]
    data: Mapped[dict] = mapped_column(JSON)


class Disclosure(Base):
    __tablename__ = "scene_disclosures"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    data: Mapped[dict] = mapped_column(JSON)
    expires: Mapped[datetime]
    revoked: Mapped[bool] = mapped_column(default=False)


class RequestRecord(Base):
    __tablename__ = "scene_requests"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    operation: Mapped[str] = mapped_column(String(32), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)


class SceneOrder(Base):
    __tablename__ = "scene_orders"
    __table_args__ = (UniqueConstraint("user_id", "business_key"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    business_key: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=clock.now)
    data: Mapped[dict] = mapped_column(JSON)


def lock_user(db, uid):
    return db.scalars(select(User).where(User.id == uid).with_for_update()).one()


def connection(db, uid, module):
    if module not in MODULES:
        fail(422, "UNKNOWN_MODULE", "服务不在关联目录内")
    record = db.get(Connection, (uid, module))
    if record is None:
        lock_user(db, uid)
        record = db.get(Connection, (uid, module))
        if record is None:
            record = Connection(user_id=uid, module=module, connected=True, version=1)
            db.add(record)
            db.flush()
    return record


def require_module(db, uid, module):
    item = connection(db, uid, module)
    if not item.connected:
        fail(409, "MODULE_DISCONNECTED", f"{MODULES[module][1]}服务未连接，请到 设置 › MCP 连接 查看。", ref=module, current_version=item.version)
    return item.version


def issue_quote(db, uid, module, operation, details, ttl_minutes=10):
    version = require_module(db, uid, module)
    expires = clock.now() + timedelta(minutes=ttl_minutes)
    if details.get("expires_at"):
        deadline = datetime.fromisoformat(details["expires_at"])
        if deadline.tzinfo:
            deadline = deadline.astimezone(clock.TZ).replace(tzinfo=None)
        expires = min(expires, deadline)
    key = ref("Q")
    data = {**details, "quote_ref": key, "module": module, "module_version": version,
            "operation": operation, "version": 1, "expires_at": iso(expires)}
    db.add(Quote(id=key, user_id=uid, expires=expires, data=data))
    db.flush()
    return with_ttl(data)


def load_quote(db, uid, ref, version=None, operation=None):
    record = db.scalar(select(Quote).where(Quote.id == ref, Quote.user_id == uid))
    if not record:
        fail(404, "QUOTE_NOT_FOUND", "报价不存在")
    data = record.data
    supported = data["operation"] if isinstance(data["operation"], list) else [data["operation"]]
    if operation and operation not in supported:
        fail(409, "OPERATION_CHANGED", "报价不适用于本次操作")
    current = require_module(db, uid, data["module"])
    if record.expires <= clock.now() or current != data["module_version"] or version not in (None, data["version"]):
        fail(409, "QUOTE_STALE", "原报价已失效，请重新核价", ref=ref, current_version=data["version"])
    return dict(data)


def get_order(db, uid, order_id):
    row = db.scalar(select(SceneOrder).where(SceneOrder.id == order_id, SceneOrder.user_id == uid).with_for_update())
    if not row:
        fail(404, "ORDER_NOT_FOUND", "订单不存在")
    return row


def check_grant(db, uid, grant_ref, recipient, purpose, subject_ref, context_ref, fields=None):
    record = db.get(Disclosure, grant_ref) if grant_ref else None
    version = require_module(db, uid, recipient)
    if not record or record.user_id != uid or record.revoked or record.expires <= clock.now():
        fail(409, "DISCLOSURE_REQUIRED", "本单需要有效的资料许可")
    d = record.data
    if (d["recipient"], d["purpose"], d["subject_ref"], d["context_ref"], d["module_version"]) != (
            recipient, purpose, subject_ref, context_ref, version) or not set(fields or []).issubset(d["fields"]):
        fail(409, "DISCLOSURE_SCOPE_CHANGED", "资料用途、接收方或订单已变化，请重新授权")
    return record


def previous_request(db, uid, op, key, payload):
    record = db.get(RequestRecord, (uid, op, key))
    if record and record.payload != payload:
        fail(409, "REQUEST_CONFLICT", "同一请求号已用于不同内容")
    return record.result if record else None


def remember(db, uid, op, key, payload, result):
    db.add(RequestRecord(user_id=uid, operation=op, request_id=key, payload=payload, result=result))
    db.flush()
    return result
