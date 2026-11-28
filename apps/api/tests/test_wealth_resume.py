from datetime import timedelta

import pytest
from sqlalchemy import select

from app import clock
from app.config import get_settings
from app.db import new_session
from app.models import ChatSession, LimitCounter, PendingAction

from .conftest import confirm, say, text, tool
from .helpers import events, pass_auth
from .test_wealth import C3, C5, only, submit


def quiz(client, text, sid=None):
    turn = say(client, text, sid)
    card = only(turn)
    assert card["type"] == "wealth_quiz"
    return turn["session_id"], card["qid"]


def save(client, sid, qid):
    card = only(submit(client, sid, qid, C3))
    assert card["type"] == "confirm"
    out = confirm(client, card).json()
    assert out["status"] == "succeeded"
    return out.get("extra_cards", [])


def resume_state(sid):
    with new_session() as db:
        return db.get(ChatSession, sid).state.get("wealth_resume")


def subscriptions(sid):
    with new_session() as db:
        return db.scalars(select(PendingAction.id).where(
            PendingAction.session_id == sid, PendingAction.tool == "wealth.subscribe")).all()


def test_expired_profile_resumes_original_subscription_after_auth(client):
    text = "买稳盈30天，1万"
    sid, qid = quiz(client, text)
    resume = resume_state(sid)
    assert resume["code"] == "WM02" and resume["qid"] == qid
    assert resume["user_text"] == "买稳盈30天,1万"  # 对话入口将全角标点规范化
    assess = only(submit(client, sid, qid, C5))
    assert resume_state(sid)["action_id"] == assess["action_id"]
    auth = confirm(client, assess).json()
    assert auth["status"] == "awaiting_auth" and not auth.get("extra_cards")
    assert subscriptions(sid) == []
    saved = pass_auth(client, auth["card"])
    assert saved["status"] == "succeeded" and saved["card"]["status_label"] == "保存测评结果成功"
    purchase, = saved["extra_cards"]
    assert purchase["type"] == "confirm" and purchase["amount"] == "10,000.00"
    assert purchase["fields"]["product"] == "WM02" and purchase["fields"]["profile_level"] == 5
    assert purchase["warning"]
    auth = confirm(client, purchase).json()
    assert auth["status"] == "awaiting_auth"
    bought = pass_auth(client, auth["card"])
    assert bought["status"] == "succeeded" and bought["card"]["status_label"] == "申购成功"
    assert events(client).count("wealth_subscribe_resumed") == 1


def test_missing_amount_prompts_and_accepts_next_message(client):
    sid, qid = quiz(client, "买活钱宝")
    notice, = save(client, sid, qid)
    assert notice["type"] == "notice" and notice["level"] == "info"
    assert notice["text"].startswith("买多少？") and "起购 1.00 元" in notice["text"]
    assert subscriptions(sid) == []
    purchase = only(say(client, "1万", sid))
    assert purchase["type"] == "confirm" and purchase["fields"]["product"] == "WM01"
    assert purchase["amount"] == "10,000.00"


def test_new_profile_below_product_risk_blocks_subscription(client):
    sid, qid = quiz(client, "买均衡配置混合，1万")
    notice, = save(client, sid, qid)
    assert notice["type"] == "notice" and notice["level"] == "error"
    assert all(word in notice["text"] for word in ("R4", "C3", "不能申购"))
    assert subscriptions(sid) == []


def test_cancelled_assessment_and_expired_questionnaire_drop_resume(client):
    sid, qid = quiz(client, "买稳盈30天，1万")
    card = only(submit(client, sid, qid, C3))
    assert client.post(f"/api/actions/{card['action_id']}/cancel").json()["status"] == "cancelled"
    assert resume_state(sid) is None
    other_sid, other_qid = quiz(client, "买活钱宝，1万")
    _, qid = quiz(client, "我想做个风险测评", sid)
    assert save(client, sid, qid) == [] and subscriptions(sid) == []

    assert resume_state(other_sid)["qid"] == other_qid
    notice = only(submit(client, other_sid, "forged", C3))
    assert notice["type"] == "notice" and "失效" in notice["text"]
    assert resume_state(other_sid) is None
    assert save(client, other_sid, other_qid) == [] and subscriptions(other_sid) == []


def test_resume_consumed_once(client):
    sid, qid = quiz(client, "买稳盈30天，1万")
    purchase, = save(client, sid, qid)
    assert purchase["type"] == "confirm" and resume_state(sid) is None
    _, qid = quiz(client, "我想做个风险测评", sid)
    assert save(client, sid, qid) == []
    assert subscriptions(sid) == [purchase["action_id"]]
    assert events(client).count("wealth_subscribe_resumed") == 1


def test_voluntary_assessment_only_returns_receipt(client):
    sid, qid = quiz(client, "我想做个风险测评")
    assert resume_state(sid) is None
    assert save(client, sid, qid) == []
    assert subscriptions(sid) == []


def test_resume_expires_after_thirty_minutes(client):
    sid, qid = quiz(client, "买稳盈30天，1万")
    clock.travel(timedelta(minutes=30, seconds=1))  # 提交之前快进，确保测评确认卡本身仍有效
    assert save(client, sid, qid) == []
    assert resume_state(sid) is None and subscriptions(sid) == []
    assert "wealth_subscribe_resumed" not in events(client)


@pytest.mark.parametrize("args,stored", [({"amount_text": 10000}, "10000"), ({}, "1万")])
def test_resume_normalizes_or_recovers_model_amount(llm_client, fake, args, stored):
    model = fake(tool("wealth_subscribe_propose", product_text="活钱宝", **args), text(""))
    sid, qid = quiz(llm_client, "买活钱宝1万")
    assert model.calls and resume_state(sid)["amount_text"] == stored
    purchase, = save(llm_client, sid, qid)
    assert purchase["type"] == "confirm" and purchase["amount"] == "10,000.00"


def test_resume_accepts_historical_integer_amount(client):
    sid, qid = quiz(client, "买活钱宝1万")
    with new_session() as db:
        session = db.get(ChatSession, sid)
        resume = {**session.state["wealth_resume"], "amount_text": 10000}
        session.state = {**session.state, "wealth_resume": resume}
        db.commit()
    purchase, = save(client, sid, qid)
    assert purchase["type"] == "confirm" and purchase["amount"] == "10,000.00"


def test_saving_old_assessment_preserves_new_submitted_resume(client):
    sid, old_qid = quiz(client, "买稳盈30天1万")
    old_card = only(submit(client, sid, old_qid, C3))
    _, new_qid = quiz(client, "买活钱宝2万", sid)
    new_card = only(submit(client, sid, new_qid, C3))
    old = confirm(client, old_card).json()
    assert old["status"] == "succeeded" and not old.get("extra_cards")
    assert resume_state(sid)["action_id"] == new_card["action_id"] and subscriptions(sid) == []
    new = confirm(client, new_card).json()
    purchase, = new["extra_cards"]
    assert new["status"] == "succeeded" and purchase["type"] == "confirm"
    assert purchase["fields"]["product"] == "WM01" and purchase["amount"] == "20,000.00"


@pytest.mark.parametrize("status", ["cancelled", "expired"])
def test_abandoning_old_assessment_preserves_new_unsubmitted_resume(client, status):
    sid, old_qid = quiz(client, "买稳盈30天1万")
    old_card = only(submit(client, sid, old_qid, C3))
    _, new_qid = quiz(client, "买活钱宝2万", sid)
    if status == "cancelled":
        old = client.post(f"/api/actions/{old_card['action_id']}/cancel").json()
    else:
        clock.travel(timedelta(seconds=get_settings().action_ttl_s + 1))
        old = confirm(client, old_card).json()
    assert old["status"] == status
    assert resume_state(sid)["qid"] == new_qid and subscriptions(sid) == []
    purchase, = save(client, sid, new_qid)
    assert purchase["type"] == "confirm" and purchase["fields"]["product"] == "WM01"
    assert purchase["amount"] == "20,000.00"


@pytest.mark.parametrize("phrase,expected", [
    ("工资1万，买活钱宝5000元", "5,000.00"),
    ("工资1万，买活钱宝", None),
    ("买活钱宝5000元或8000元", None),
    ("买活钱宝，工资1万", None),
    ("买一万活钱宝5000元", None),
    ("工资1万，拿5,000.50元买活钱宝", "5,000.50"),
])
def test_resume_only_uses_purchase_clause_amount(client, phrase, expected):
    sid, qid = quiz(client, phrase)
    assert subscriptions(sid) == []
    card, = save(client, sid, qid)
    if expected:
        assert card["type"] == "confirm" and card["amount"] == expected
        assert card["fields"]["product"] == "WM01"
    else:
        assert card["type"] == "notice" and card["text"].startswith("买多少？")
        assert subscriptions(sid) == []
        with new_session() as db:
            assert not any(db.scalars(select(LimitCounter.reserved_fen)))


def test_resume_rechecks_model_and_historical_amount_against_purchase_clause(llm_client, fake):
    fake(tool("wealth_subscribe_propose", product_text="活钱宝", amount_text="1万"), text(""))
    sid, qid = quiz(llm_client, "工资1万，买活钱宝5000元")
    assert resume_state(sid)["amount_text"] == "5000元"
    with new_session() as db:
        session = db.get(ChatSession, sid)
        legacy = {**session.state["wealth_resume"], "amount_text": "1万"}
        session.state = {**session.state, "wealth_resume": legacy}
        db.commit()
    card, = save(llm_client, sid, qid)
    assert card["type"] == "confirm" and card["amount"] == "5,000.00"


def test_empty_buy_card_cannot_reuse_previous_message_amount(client):
    sid, _ = quiz(client, "买稳盈30天1万")
    result = say(client, "", sid, selection={"type": "wealth_buy", "code": "WM01"})
    qid = only(result)["qid"]
    card, = save(client, sid, qid)
    assert card["type"] == "notice" and card["text"].startswith("买多少？")
    assert subscriptions(sid) == []


@pytest.mark.parametrize("profile", ["expired", "missing"])
def test_repurchase_card_resumes_same_product_without_amount(client, profile):
    from app.models import RiskProfile

    if profile == "missing":
        with new_session() as db:
            for previous in db.scalars(select(RiskProfile).where(RiskProfile.user_id == 1)):
                db.delete(previous)
            db.commit()
    turn = say(client, "我的理财")
    row = next(item for item in only(turn)["items"] if item["code"] == "WM04")
    sid = turn["session_id"]
    quiz_card = only(say(client, "", sid, selection={"type": "wealth_buy", "code": row["code"]}))
    assert quiz_card["type"] == "wealth_quiz"
    resume = resume_state(sid)
    assert resume["code"] == row["code"] and resume["amount_text"] is None and resume["qid"] == quiz_card["qid"]
    notice, = save(client, sid, quiz_card["qid"])
    assert notice["type"] == "notice" and notice["text"].startswith("买多少？") and row["name"] in notice["text"]
    assert resume_state(sid) is None and subscriptions(sid) == []
    purchase = only(say(client, "5000", sid))
    assert purchase["type"] == "confirm" and purchase["fields"]["product"] == row["code"]
    assert purchase["amount"] == "5,000.00" and "风险揭示" in purchase["warning"]


def test_repurchase_card_rechecks_sale_after_assessment(client):
    from app.models import WealthProduct

    turn = say(client, "", selection={"type": "wealth_buy", "code": "WM04"})
    sid, qid = turn["session_id"], only(turn)["qid"]
    with new_session() as db:
        db.get(WealthProduct, "WM04").status = "closed"
        db.commit()
    notice, = save(client, sid, qid)
    assert notice["type"] == "notice" and "暂停销售" in notice["text"]
    assert resume_state(sid) is None and subscriptions(sid) == []
