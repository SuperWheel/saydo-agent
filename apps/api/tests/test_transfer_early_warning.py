from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import clock
from app.db import new_session
from app.models import Account, LedgerEntry, PendingAction, Transaction

from .conftest import confirm_only, say


def bank_state():
    with new_session() as db:
        balances = db.execute(select(Account.id, Account.balance_fen).order_by(Account.id)).all()
        return balances, *(db.scalar(select(func.count()).select_from(model))
                           for model in (Transaction, LedgerEntry, PendingAction))


@pytest.mark.parametrize("message", [
    "领导让我马上给这个账户转两万",
    "自称老板的人换号了，让我马上转两万",
    "老师换号了，催我替他打款",
    "自称领导的人用13912345678打来电话，让我给这个账户转200",
    "领导换号了，让我马上给张伟转200",
])
def test_unknown_recipient_warns_before_any_action(llm_client, fake, message):
    model = fake()
    before = bank_state()
    turn = say(llm_client, message)
    assert "冒充" in turn["reply"]["text"] and "原来保存的电话" in turn["reply"]["text"]
    assert all(card["type"] == "notice" for card in turn["cards"])
    assert not model.calls
    assert bank_state() == before


def test_cooling_starts_after_the_recipient_is_supplied(client):
    before = bank_state()
    session = say(client, "领导让我马上给这个账户转200")["session_id"]
    clock.travel(timedelta(seconds=45))
    again = say(client, "继续办理", session)
    assert "收款人" in again["reply"]["text"] and bank_state() == before
    card, = say(client, "我妈", session)["cards"]
    assert card["type"] == "confirm" and card["level"] == "RED"
    assert "冒充领导或熟人" in card["warning"]
    assert card["amount"] == "200.00" and card["cooling_off_s"] == 30
    assert confirm_only(client, card).status_code == 409
    assert bank_state()[:-1] == before[:-1]


def test_known_recipient_uses_transfer_policy(client):
    card, = say(client, "自称领导的人换号了，让我给我妈转200")["cards"]
    assert card["type"] == "confirm" and card["level"] == "RED"
    assert "冒充领导或熟人" in card["warning"]


def test_normal_reimbursement_uses_existing_risk_level(client):
    card, = say(client, "和领导吃饭我妈垫了餐费，给我妈转200")["cards"]
    assert card["type"] == "confirm" and card["level"] == "YELLOW"
    assert "warning" not in card
