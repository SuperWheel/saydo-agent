"""REQ-0014 欢迎卡数据接口 GET /api/welcome。"""

import pytest
from sqlalchemy import delete, update

from app import clock
from app.config import get_settings
from app.db import new_session
from app.models import Account, DebitAgreement, User, WealthHolding, WishPot

from .conftest import enter
from .test_account_session import browser, sign_in  # noqa: F401  browser 是 fixture


def _welcome(client):
    response = client.get("/api/welcome")
    assert response.status_code == 200, response.text
    return response.json()


def _question_texts(client):
    return [question["text"] for question in _welcome(client)["questions"]]


def _assert_welcome_denied(client, required_header):
    welcome = client.get("/api/welcome")
    accounts = client.get("/api/accounts")
    assert welcome.status_code == accounts.status_code == 401
    assert welcome.headers[required_header] == accounts.headers[required_header] == "1"


def test_welcome_requires_entry_token(client):
    client.headers.pop("X-Entry-Token")
    _assert_welcome_denied(client, "X-Entry-Required")


@pytest.mark.parametrize("entry_required", [True, False])
def test_session_welcome_uses_signed_in_user(browser, monkeypatch, entry_required):  # noqa: F811
    monkeypatch.setenv("ENTRY_FACE_REQUIRED", str(entry_required).lower())
    get_settings.cache_clear()
    _assert_welcome_denied(browser, "X-Login-Required")
    user_id = sign_in(browser)["user"]["id"]
    assert user_id != 1
    if entry_required:
        _assert_welcome_denied(browser, "X-Entry-Required")
        enter(browser)

    with new_session() as db:
        db.get(User, user_id).name = "欢迎测试用户"
        db.execute(update(WealthHolding).where(WealthHolding.user_id == user_id).values(status="redeemed", units_c=0))
        db.commit()
    data = _welcome(browser)
    assert data["name"] == "欢迎测试用户"
    assert "我的理财这个月赚了多少" not in [question["text"] for question in data["questions"]]


SEED_QUESTIONS = [
    "我每个月订阅花多少", "我的理财这个月赚了多少",
    "我还有多少钱", "上个月的账单报告", "有什么适合我的理财", "我的联系人", "这个月钱都花在哪了", "最近有没有异常扣费",
]


def test_seeded_welcome_contract(client):
    data = _welcome(client)
    assert set(data) == {"greeting", "name", "questions", "services"}
    assert data["name"] == "李明"
    assert [s["key"] for s in data["services"]] == [
        "balance", "transfer", "bill", "card", "wealth", "subscription", "pot", "contacts"]
    assert data["services"][1] == {"key": "transfer", "label": "转账", "text": "我要转账"}
    texts = [question["text"] for question in data["questions"]]
    assert texts == SEED_QUESTIONS
    assert all(action not in text for text in texts for action in ("转账", "锁卡", "取消", "开通"))


def test_welcome_greeting_follows_clock(client, monkeypatch):
    at = clock.now()
    for hour, greeting in (
        (0, "晚上好"), (4, "晚上好"), (5, "上午好"), (10, "上午好"),
        (11, "中午好"), (12, "中午好"), (13, "下午好"), (17, "下午好"), (18, "晚上好"),
    ):
        monkeypatch.setattr(clock, "now", lambda: at.replace(hour=hour))
        assert _welcome(client)["greeting"] == greeting


def test_subscription_question_needs_active_withhold_agreement(client):
    question = "我每个月订阅花多少"
    with new_session() as db:
        db.execute(update(DebitAgreement).where(DebitAgreement.kind == "withhold").values(status="stopped"))
        db.commit()
    assert question not in _question_texts(client)
    with new_session() as db:  # 只有免密支付协议不算订阅
        db.execute(delete(DebitAgreement).where(DebitAgreement.kind == "withhold"))
        db.commit()
    texts = _question_texts(client)
    assert question not in texts and len(texts) == 8


def test_active_pot_adds_pot_question(client):
    with new_session() as db:
        pot_account = Account(user_id=1, kind="pot", name="买礼物", card_tail="0001", balance_fen=0)
        db.add(pot_account)
        db.flush()
        db.add(WishPot(id="P-welcome", user_id=1, account_id=pot_account.id, purpose="买礼物"))
        db.commit()
    texts = _question_texts(client)
    assert len(texts) == 8 and texts[2] == "我的心愿罐"


def test_empty_account_still_gets_eight_general_questions(client, monkeypatch):
    with new_session() as db:
        user = User(name="空账户", phone_masked="")
        db.add(user)
        db.commit()
    monkeypatch.setenv("DEMO_USER_ID", str(user.id))
    get_settings.cache_clear()
    enter(client)
    assert _question_texts(client) == [
        "我还有多少钱", "上个月的账单报告", "有什么适合我的理财", "我的联系人",
        "这个月钱都花在哪了", "最近有没有异常扣费", "我的银行卡", "看看这个月的账单",
    ]


def test_welcome_reads_no_transactions(client):
    """推荐条件只看几张小表，不读流水（流水可能很大）。"""
    from sqlalchemy import event
    from app.db import get_engine
    sql = []
    def grab(conn, cursor, statement, *args):
        sql.append(statement)
    event.listen(get_engine(), "before_cursor_execute", grab)
    try:
        _welcome(client)
    finally:
        event.remove(get_engine(), "before_cursor_execute", grab)
    assert not [s for s in sql if "transactions" in s.lower()]


def test_every_welcome_phrase_gets_a_reply(client):
    """欢迎卡上能点的每一句，在现有流程里都有正常回复（不报错、不空）。"""
    data = _welcome(client)
    phrases = {q["text"] for q in data["questions"]} | {s["text"] for s in data["services"]}
    phrases |= {"我的银行卡", "看看这个月的账单", "我的心愿罐"}
    for text in sorted(phrases):
        r = client.post("/api/chat", json={"text": text})
        assert r.status_code == 200, (text, r.text)
        assert r.json()["reply"]["text"].strip(), text
