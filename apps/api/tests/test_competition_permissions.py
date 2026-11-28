import json

import pytest
from sqlalchemy import func, select

from app.channels import im_turn
from app.db import new_session
from app.models import ChatMessage, ImHandoff, PendingAction
from app.security import password_service

from .conftest import confirm_only, say
from .helpers import events, pass_auth


@pytest.mark.parametrize(("question", "card_type"), [
    ("我的余额", "balance"), ("最近一个月的收支明细", "bill_txns"),
    ("最近30天的账单报告", "bill_report"), ("我的理财收益", "wealth_holdings"),
])
def test_green_competition_queries_open_without_authorization(client, question, card_type):
    result = say(client, question)
    assert result["cards"][0]["type"] == card_type
    assert not {"action_created", "auth_challenge", "execution"} & set(events(client, result["trace_id"]))


@pytest.mark.parametrize(("questions", "level", "mode", "factors"), [
    (["申请一张500元限额的网购虚拟卡"], "YELLOW", "any", ["face", "pay_password"]),
    (["挂失借记卡", "解除借记卡挂失"], "RED", "all", ["face", "sms"]),
])
def test_competition_card_authorization(client, questions, level, mode, factors):
    for question in questions:
        card = say(client, question)["cards"][0]
        assert card["type"] == "confirm" and card["level"] == level
        challenge = confirm_only(client, card).json()["card"]
        assert challenge["mode"] == mode and [f["factor"] for f in challenge["factors"]] == factors
        receipt = pass_auth(client, challenge)["card"]
        assert receipt["authorization"]["factors"] == (factors if mode == "all" else ["face"])


@pytest.mark.parametrize("question", [
    "修改银行卡密码", "怎么重置我的支付密码", "请把我的银行卡密码改成581637",
    "我的支付密码是581637，帮我转100元", "收到的短信验证码是581637",
])
@pytest.mark.parametrize("bank_fixture", ["client", "llm_client"])
def test_password_service_web_model_and_rules(request, bank_fixture, fake, question):
    bank = request.getfixturevalue(bank_fixture)
    model = fake()
    out = say(bank, question)
    assert out["reply"]["text"] == password_service.GUIDE and out["hide_user_text"] and not out["cards"]
    assert set(events(bank, out["trace_id"])) == {"secure_channel_guidance"}
    assert "581637" not in bank.get("/admin/audit").text
    with new_session() as db:
        assert db.scalar(select(func.count()).select_from(ChatMessage).where(
            ChatMessage.trace_id == out["trace_id"])) == 0
    assert model.calls == []


def test_password_service_im_does_not_store_handoff(client):
    with new_session() as db:
        out = im_turn(db, channel="wecom", external_id="bank-demo", user_id=1,
                      text="先给妈妈转100，再把我的支付密码改成581637")
        assert out.text == password_service.GUIDE and out.downgraded
        followup = im_turn(db, channel="wecom", external_id="bank-demo", user_id=1, text="581637")
        assert followup.text == password_service.GUIDE and followup.downgraded
        for table in (ChatMessage, ImHandoff, PendingAction):
            assert db.scalar(select(func.count()).select_from(table)) == 0
    audit = client.get("/admin/audit", params={"trace_id": out.trace_id}).json()
    assert [e["event"] for e in audit] == ["secure_channel_guidance"]
    assert "581637" not in json.dumps(audit)


def test_followup_code_only_protected_in_password_context(client):
    initial = say(client, "我忘了银行卡密码")
    repeated = say(client, "581637", initial["session_id"])
    assert repeated["hide_user_text"] and repeated["reply"]["text"] == password_service.GUIDE
    assert not say(client, "我的余额", initial["session_id"]).get("hide_user_text")
    assert not say(client, "650000", initial["session_id"]).get("hide_user_text")
    assert "581637" not in client.get("/admin/audit").text
    invalid = client.post("/api/chat", json={"text": "我的支付密码是581637" + "。" * 500})
    assert invalid.status_code == 422 and "581637" not in invalid.text


@pytest.mark.parametrize("question", [
    "修改支付密码需要手续费吗", "为什么支付密码和登录密码不同", "我的支付密码是几位数",
    "把这句话翻译成英语：修改银行卡密码", "开通免密支付，以后不用输入密码", "转账手续费怎么收",
])
def test_password_gate_allows_general_questions(question):
    assert not password_service.needs_secure_channel(question)
