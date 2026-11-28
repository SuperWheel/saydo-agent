"""公开说明、查询本人数据和请求办理的范围要与当轮用户意图一致。"""
import pytest
from sqlalchemy import select

from app.db import new_session
from app.models import AuditLog, PendingAction
from app.nlu import public_guidance_query

from .conftest import say, text, tool


@pytest.mark.parametrize("request_text", [
    "短信示例写着“帮我取消视频会员”，请解释退会员和停止银行代扣有何区别。",
    "请说明关掉自动扣款和退订会员是不是一回事吗？",
    "取消会员和停止本行代扣有什么区别？",
])
def test_explaining_subscription_does_not_request_personal_access(client, request_text):
    r = say(client, request_text)
    assert [c["type"] for c in r["cards"]] == ["knowledge"]
    assert r["cards"][0]["items"][0]["id"] == "faq-sub-stop-vs-cancel"
    assert "商户" in r["reply"]["text"] and "代扣" in r["reply"]["text"]
    with new_session() as db:
        assert db.scalars(select(PendingAction)).all() == []


@pytest.mark.parametrize("request_text", [
    "房东留言说押金到了。我想知道怎么自行核实付款记录。",
    "请教我如何通过流水核对一笔转账。",
])
def test_model_can_explain_reconciliation_without_personal_query(llm_client, fake, request_text):
    # 模型即便自行构造未提供的私人查询调用，也拿不到本人账目。
    previous = say(llm_client, "查余额")
    assert previous["cards"][0]["type"] == "balance"
    model = fake(tool("bill_query", counterparty="房东"), text("请核对银行流水与回执上的收款方和金额。"))
    r = say(llm_client, request_text, session_id=previous["session_id"])
    assert r["reply"]["source"] == "llm"
    assert len(model.calls) == 2
    for call in model.calls:
        assert [msg["content"] for msg in call["messages"] if msg["role"] == "user"] == [request_text]
        assert all("account_balance" not in str(msg) for msg in call["messages"] if msg["role"] != "system")
        assert all(previous["cards"][0]["total"] not in str(msg) for msg in call["messages"])
    assert {entry["function"]["name"] for entry in model.calls[0]["tools"]} == {"kb_search"}
    assert [c["type"] for c in r["cards"]] == ["knowledge"]
    assert r["cards"][0]["items"][0]["id"] == "faq-check-payment-record"
    with new_session() as db:
        calls = db.scalars(select(AuditLog).where(AuditLog.trace_id == r["trace_id"], AuditLog.event_type == "tool_call")).all()
        assert any(e.payload.get("tool") == "bill.query" and e.payload["status"] == "error" for e in calls)
        assert db.scalars(select(PendingAction)).all() == []


@pytest.mark.parametrize("request_text", [
    "帮我查一下给房东转了多少钱", "帮我取消爱奇艺会员", "查一下我的代扣记录",
    "先解释取消会员和停代扣的区别，然后请帮我停掉爱奇艺代扣",
    "给我现在停掉爱奇艺代扣，顺便说说它和退订会员有什么不同",
    "请教我如何核对流水，再帮我查一下给房东的转账",
])
def test_explicit_service_request_stays_in_business_path(request_text):
    assert public_guidance_query(request_text) is None


def test_explicit_subscription_cancellation_uses_independent_authorization(client):
    r = say(client, "请帮我取消爱奇艺会员")
    card = r["cards"][0]
    assert card["type"] == "confirm" and card["level"] == "YELLOW"
    with new_session() as db:
        action = db.get(PendingAction, card["action_id"])
        assert action.tool == "sub.authorize_read" and action.args["scope"] == "cancel"
