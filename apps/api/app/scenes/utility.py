"""D06–D12 公共支付 HTTP 入口，及 H06/H12/L11 使用的领域操作。"""

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..routes import current_user_id, require_entry
from . import utility_provider as provider
from . import utility_rules as rules
from .common import lock_user, require_module
from .utility_provider import execute, reconcile, resolve
from .utility_rules import tick

__all__ = ["router", "execute", "reconcile", "resolve", "tick"]
router = APIRouter(prefix="/api/scene/utility", dependencies=[Depends(require_entry)])


def _access(db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    lock_user(db, uid)
    version = require_module(db, uid, "utility")
    return db, uid, version


@router.get("/accounts")
def list_accounts(ctx=Depends(_access)):
    db, uid, _ = ctx
    result = provider.accounts(uid)
    db.commit()
    return {"accounts": result, "current_period": provider.current_period()}


@router.get("/accounts/{household_ref}/bills")
def list_bills(household_ref: str, period: str, ctx=Depends(_access)):
    db, uid, _ = ctx
    provider.collect_due(db, uid)
    rows = provider.bills(db, uid, household_ref, period)
    result = [provider.bill_view(bill) for bill in rows]
    db.commit()
    return {"bills": result}


@router.get("/meters/{meter_ref}")
def get_meter(meter_ref: str, ctx=Depends(_access)):
    db, uid, _ = ctx
    provider.collect_due(db, uid)
    reading = provider.meter(db, uid, meter_ref)
    result = provider.meter_view(reading, pending=provider.pending_topup(db, reading))
    db.commit()
    return result


class TopupQuote(rules.Input):
    meter_ref: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1)
    denom_fen: int = Field(gt=0)


@router.post("/topup-quotes")
def topup_quote(body: TopupQuote, ctx=Depends(_access)):
    db, uid, _ = ctx
    provider.collect_due(db, uid)
    quote = provider.topup_quote(db, uid, body.meter_ref, body.version, body.denom_fen)
    db.commit()
    return quote


@router.get("/rules")
def list_rules(db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    items = db.scalars(select(rules.UtilityRule).where(rules.UtilityRule.user_id == uid)
                       .order_by(rules.UtilityRule.id)).all()
    notices = db.scalars(select(rules.UtilityNotice).where(rules.UtilityNotice.user_id == uid)
                         .order_by(rules.UtilityNotice.event_key)).all()
    return {"rules": [rules.view(item) for item in items], "reminders": [row.event for row in notices]}


@router.post("/rules")
def create_rule(body: rules.CreateRule, ctx=Depends(_access)):
    db, uid, version = ctx
    result = rules.create(db, uid, body, version)
    db.commit()
    return result


@router.patch("/rules/{rule_id}")
def update_rule(rule_id: str, body: rules.UpdateRule, db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    lock_user(db, uid)
    rule = rules.update(db, uid, rule_id, body)
    db.flush()
    if rule.state == "active":
        tick(db, uid)
    result = rules.view(rule)
    db.commit()
    return result
