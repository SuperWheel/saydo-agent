"""业务记录按当前用户读取。拒绝事件只保留请求方、资源类型和请求编号。"""

import secrets

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..core_mock.ledger import LedgerError
from ..models import (AABill, AAShare, Account, AuthChallenge, BreakerTrip, Card,
                      ChatSession, Contact, DebitAgreement, ImHandoff, MerchantOrder,
                      PaymentMandate, PendingAction, ScheduledTransfer, TaskPlan, Transaction,
                      WealthHolding, WishPot)

# 这些记录通过父记录确定归属。
_PARENTS = {AAShare: AABill, AuthChallenge: PendingAction, Transaction: Account}
_SELECTION_MODELS = {
    "account_id": Account, "from_account_id": Account, "to_account_id": Account,
    "card_id": Card, "funding_card_id": Card, "from_card_id": Card,
    "contact_id": Contact, "pot_id": WishPot, "refund_to_pot": WishPot,
    "action_id": PendingAction, "mandate_id": PaymentMandate, "agreement_id": DebitAgreement,
    "holding_id": WealthHolding, "plan_id": TaskPlan, "bill_id": AABill, "share_id": AAShare,
    "aa_bill_id": AABill, "aa_share_id": AAShare, "order_id": MerchantOrder,
    "schedule_id": ScheduledTransfer, "txn_id": Transaction, "transaction_id": Transaction,
    "trip_id": BreakerTrip, "session_id": ChatSession,
}


def owned_query(model, user_id: int):
    stmt = select(model)
    if parent := _PARENTS.get(model):
        return stmt.join(parent).where(parent.user_id == user_id)
    return stmt.where(model.user_id == user_id)


def owned(db: Session, model, record_id, user_id: int):
    key = model.code if model is ImHandoff else model.id
    if type(record_id) is not key.type.python_type:
        return None
    if type(record_id) is int and not 0 < record_id <= 2**63 - 1:
        return None
    return db.scalar(owned_query(model, user_id).where(key == record_id))


class OwnershipError(LedgerError):
    def __init__(self, model, record_id):
        super().__init__("记录不存在")
        self.model, self.record_id = model, record_id


def require_link(db, model, record_id, user_id):
    row = owned(db, model, record_id, user_id)
    if row is None:
        raise OwnershipError(model, record_id)
    return row


def replay(db, model, key: str, user_id: int):
    """已有幂等结果只允许原用户重用，跨用户键冲突时在业务写入前终止。"""
    match = model.idempotency_key == key
    row = db.scalar(owned_query(model, user_id).where(match))
    if row is None and db.scalar(select(model.id).where(match)) is not None:
        raise OwnershipError(model, key)
    return row


def _references(fields: dict):
    for key, value in fields.items():
        if value is not None and (model := _SELECTION_MODELS.get(key)):
            yield model, value


def check_references(db, user_id: int, fields: dict):
    """校验结构化参数中的业务编号，失败时交由事务入口记录审计。"""
    for model, value in _references(fields):
        require_link(db, model, value, user_id)


def record_denied(db: Session, user_id: int, model, record_id, *, trace_id: str | None = None):
    if isinstance(record_id, str):
        record_id = record_id[:64]
    elif type(record_id) is not int or record_id.bit_length() > 64:
        record_id = None
    audit.record(db, trace_id or secrets.token_hex(8), "access_denied",
                 {"user_id": user_id, "resource_type": model.__tablename__, "resource_id": record_id})


def require_request_record(db: Session, model, record_id, user_id: int):
    """在业务写入前校验请求。单独提交拒绝审计后，接口按找不到记录返回。"""
    row = owned(db, model, record_id, user_id)
    if row is None:
        record_denied(db, user_id, model, record_id)
        db.commit()
        raise HTTPException(404, "记录不存在")
    return row


def _exists(db: Session, model, record_id) -> bool:
    key = model.code if model is ImHandoff else model.id
    if type(record_id) is not key.type.python_type:
        return False
    if type(record_id) is int and not 0 < record_id <= 2**63 - 1:
        return False
    return db.scalar(select(key).where(key == record_id)) is not None


def _foreign(db: Session, model, record_id, user_id: int) -> bool:
    """记录存在但不属于当前用户。不存在的编号（例如重置演示数据后旧卡片上的编号）不算越权。"""
    return owned(db, model, record_id, user_id) is None and _exists(db, model, record_id)


_MISSING = {int: 0, str: "-"}  # 不对应任何记录的编号：主键从 1 开始，字符串编号不会是「-」


def foreign_chat_refs(db: Session, user_id: int, session_id: str | None,
                      selection: dict | None) -> tuple[bool, dict | None]:
    """检查对话请求里的会话编号和选择里的记录编号。别人的每一项各记一条拒绝审计并提交。

    返回（会话属于别人，替换后的选择）：选择里别人的记录编号换成不存在的编号，后续流程和猜了一个不存在的编号走同一条路，
    对外的响应一致，看不出别人的记录是否存在；是否越权只记在审计里。
    """
    foreign_session = session_id is not None and _foreign(db, ChatSession, session_id, user_id)
    if foreign_session:
        record_denied(db, user_id, ChatSession, session_id)
    masked = dict(selection) if selection else selection
    for key, value in (selection or {}).items():
        model = _SELECTION_MODELS.get(key)
        if model is not None and value is not None and _foreign(db, model, value, user_id):
            record_denied(db, user_id, model, value)
            masked[key] = _MISSING[type(value)]
    if foreign_session or masked != selection:
        db.commit()
    return foreign_session, masked
