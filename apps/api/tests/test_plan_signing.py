"""Bank-authenticated shopping plans: signed terms, original order, and expiry."""

from dataclasses import replace

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.agent import planner
from app.core_mock import shops
from app.db import new_session
from app.models import AuthChallenge, MerchantOrder, PendingAction, TaskPlan, Transaction

from .conftest import confirm_only, say
from .helpers import pass_auth
from .test_plan import card, op, plan_of, sync
from .test_plan_funds import scan
from .test_pot_detail import deposit


REQUEST = "后天用心愿罐的钱给妈妈买一双鞋，100元以内"


def quote(monkeypatch, fen):
    monkeypatch.setattr(shops, "CATALOG", [replace(i, price_fen=fen) if i.sku == "S303" else i
                                          for i in shops.CATALOG])


def draft(client, monkeypatch):
    deposit(client)
    quote(monkeypatch, 9700)
    result = say(client, REQUEST)
    return result["session_id"], plan_of(result)


def paid_counts():
    with new_session() as db:
        return (db.query(MerchantOrder).count(),
                db.query(Transaction).filter(Transaction.idempotency_key.like("plan:%")).count())


@pytest.mark.parametrize("due_fen,expected", [(9800, 1), (10100, 0)])
def test_bank_signature_and_quote_cap(client, monkeypatch, due_fen, expected):
    sid, plan = draft(client, monkeypatch)
    sign = plan["sign_action"]
    assert sign["level"] == "YELLOW" and dict(sign["rows"])["单项上限"] == "¥100.00"
    auth = confirm_only(client, sign).json()
    assert auth["status"] == "awaiting_auth"
    with new_session() as db:
        assert db.get(TaskPlan, plan["plan_id"]).status == "draft"
    assert pass_auth(client, auth["card"])["status"] == "succeeded"
    assert plan_of(sync(client, sid))["status"] == "waiting"
    quote(monkeypatch, due_fen)
    scan(plan["due_at"])
    scan()
    assert paid_counts() == (expected, expected)
    with new_session() as db:
        assert db.query(AuthChallenge).filter_by(action_id=sign["action_id"], status="passed").count() == 1
        if expected:
            order = db.query(MerchantOrder).one()
            assert order.amount_fen == due_fen
            payment = db.query(PendingAction).filter_by(tool="order.pay", status="succeeded").one()
            assert payment.display["authorization"]["signing_action_id"] == sign["action_id"]
            assert db.query(AuthChallenge).filter_by(action_id=payment.id).count() == 0


def test_legacy_plan_prompts_for_real_signature(client, monkeypatch):
    sid, plan = draft(client, monkeypatch)
    with new_session() as db:
        p = db.get(TaskPlan, plan["plan_id"])
        p.status = "waiting"
        p.steps[-1].pop("signature_id")
        flag_modified(p, "steps")
        db.commit()
    event = scan(plan["due_at"])[0]
    assert plan_of(event)["steps"][-1]["status"] == "awaiting_signature" and paid_counts() == (0, 0)
    sign = card(event)
    assert sign["title"] == "签署购物计划" and sign["action_id"] != plan["sign_action"]["action_id"]
    assert pass_auth(client, confirm_only(client, sign).json()["card"])["status"] == "succeeded"
    assert plan_of(sync(client, sid))["status"] == "done"
    scan()
    assert paid_counts() == (1, 1)


def test_cancelled_plan_cannot_be_signed(client, monkeypatch):
    sid, plan = draft(client, monkeypatch)
    op(client, sid, plan, "cancel")
    response = confirm_only(client, plan["sign_action"])
    if response.status_code == 200 and response.json()["status"] == "awaiting_auth":
        assert pass_auth(client, response.json()["card"])["status"] != "succeeded"
    scan(plan["due_at"])
    assert paid_counts() == (0, 0)


@pytest.mark.parametrize("change", ["recipient", "budget", "sku", "source", "date"])
def test_changed_node_cannot_spend_using_prior_scope(client, monkeypatch, change):
    sid, plan = draft(client, monkeypatch)
    op(client, sid, plan, "confirm")
    with new_session() as db:
        p = db.get(TaskPlan, plan["plan_id"])
        node = p.steps[-1]
        if change == "recipient":
            p.steps[-2]["args"]["for_whom"] = node["purchase"]["for_whom"] = "爸爸"
        elif change == "budget":
            node["purchase"]["budget_fen"] += 1000
        elif change == "sku":
            node["purchase"]["sku"] = "S301"
        elif change == "source":
            node["args"].pop("pot_id")
            node["args"]["payment_source"] = "debit"
        else:
            node["purchase"]["delivery_date"] = "2026-12-30"
        flag_modified(p, "steps")
        db.commit()
    scan(plan["due_at"])
    assert paid_counts() == (0, 0)
    with new_session() as db:
        updated = db.get(TaskPlan, plan["plan_id"]).steps[-1]
        assert updated["status"] == "awaiting_signature"
        assert updated["signature_id"] != plan["sign_action"]["action_id"]


def test_unknown_order_only_checks_original(client, monkeypatch):
    sid, plan = draft(client, monkeypatch)
    op(client, sid, plan, "confirm")
    original = planner.plan_signing.pay

    def submitted(db, plan, step, action):
        action.status = "unknown"
        action.result = {"status": "unknown"}
        return "unknown", {"type": "notice", "text": "商户处理结果待查"}

    monkeypatch.setattr(planner.plan_signing, "pay", submitted)
    p = plan_of(scan(plan["due_at"])[0])
    assert p["steps"][-1]["status"] == "unknown"
    monkeypatch.setattr(planner.plan_signing, "pay", original)
    op(client, sid, p, "advance")
    op(client, sid, p, "cancel")
    scan()
    with new_session() as db:
        assert db.query(PendingAction).filter_by(tool="order.pay").count() == 1
    assert paid_counts() == (0, 0)
