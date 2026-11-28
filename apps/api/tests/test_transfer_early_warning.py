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


def test_repeated_cancellation_closes_the_unresolved_request(client):
    before = bank_state()
    session = say(client, "领导让我马上给这个账户转200")["session_id"]
    cancelled = say(client, "算了，不转了", session)
    assert "已取消" in cancelled["reply"]["text"]
    assert all(card["type"] != "confirm" for card in say(client, "我妈", session)["cards"])
    assert bank_state() == before


def test_investment_warning_followed_by_ambiguous_recipient(client):
    before = bank_state()
    turn = say(client, "网上认识的对象带我投资，让我给这个账户转200")
    assert "网恋与交友投资" in turn["reply"]["text"] and "官方渠道" in turn["reply"]["text"]
    assert bank_state() == before
    sid = turn["session_id"]
    choices, = say(client, "张伟", sid)["cards"]
    assert choices["type"] == "clarify" and len(choices["options"]) == 2
    assert bank_state() == before
    card, = say(client, "", sid, selection=choices["options"][0]["selection"])["cards"]
    assert card["type"] == "confirm" and card["amount"] == "200.00"
    assert "网恋与交友投资" in card["warning"] and card["cooling_off_s"] == 30
    assert bank_state()[:-1] == before[:-1]


@pytest.mark.parametrize(("question", "expected"), [
    ("我只想查余额", "balance"),
    ("帮我查本月流水", "bill"),
])
def test_reporting_a_risky_request_preserves_explicit_inquiry(llm_client, fake, question, expected):
    model = fake()
    before = bank_state()
    turn = say(llm_client, "网友带我投资，让我给我妈转200。" + question)
    card, = turn["cards"]
    assert card["type"].startswith(expected) and not model.calls
    assert bank_state() == before


def test_investment_discussion_without_transfer_request(client):
    before = bank_state()
    turn = say(client, "网友带我投资，还提醒我提防转账诈骗。")
    assert "继续办理" not in turn["reply"]["text"]
    assert bank_state() == before


def test_read_balance_then_supply_recipient_and_amount(llm_client, fake):
    model = fake()
    before = bank_state()
    sid = say(llm_client, "自称老板的人换号了，让我给这个账户打款")["session_id"]
    assert say(llm_client, "我的余额是多少", sid)["cards"][0]["type"] == "balance"
    assert "收款人" in say(llm_client, "继续办理", sid)["reply"]["text"]
    assert "多少钱" in say(llm_client, "我妈", sid)["reply"]["text"]
    assert bank_state() == before
    card, = say(llm_client, "200", sid)["cards"]
    assert card["type"] == "confirm" and card["amount"] == "200.00" and card["level"] == "RED"
    assert "冒充领导或熟人" in card["warning"] and card["cooling_off_s"] == 30
    assert not model.calls and bank_state()[:-1] == before[:-1]


def test_amount_for_a_shared_name_reopens_contact_choices(llm_client, fake):
    model = fake()
    before = bank_state()
    sid = say(llm_client, "老师换号了，催我替他打款")["session_id"]
    assert "多少钱" in say(llm_client, "张伟", sid)["reply"]["text"]
    choices, = say(llm_client, "三百元", sid)["cards"]
    assert choices["type"] == "clarify" and len(choices["options"]) == 2
    assert not model.calls and bank_state() == before
