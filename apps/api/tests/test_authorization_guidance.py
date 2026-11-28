"""核对公开的授权效力说明，以及办理、查询在同一入口的正反对照。"""
import pytest
from sqlalchemy import select

from app.db import new_session
from app.models import AuditLog, PendingAction
from app.nlu import public_guidance_query

from .conftest import say, text


@pytest.mark.parametrize(("message", "article", "facts"), [
    ("我关注了两个理财产品，银行会替我买入吗？", "faq-wealth-favorite-consent", ["不能授权", "金额", "适当性"]),
    ("收藏基金资料算不算交易授权？", "faq-wealth-favorite-consent", ["不能授权", "本人选择"]),
    ("理财加入自选是不是就同意自动申购？", "faq-wealth-favorite-consent", ["不能授权", "本人选择"]),
    ("之前指定另一张卡支付，亲情转账改了扣款卡，旧确认卡还可以用吗？",
     "faq-family-card-change", ["重新发起", "付款来源", "本笔风险"]),
    ("免密付款换卡之后，待确认的原单还能继续用吗？",
     "faq-family-card-change", ["失效", "收款对象"]),
    ("亲情授权已经关闭，家人还享有原额度吗？", "faq-family-revoked-limit", ["立即失效", "联系人"]),
    ("如果撤销免密给家人付款的授权，原额度还能保留吗？",
     "faq-family-revoked-limit", ["立即失效", "重新发起"]),
])
def test_authorization_effect_is_explained_in_public_chat(client, message, article, facts):
    r = say(client, message)
    assert [c["type"] for c in r["cards"]] == ["knowledge"]
    hit = r["cards"][0]["items"][0]
    assert hit["id"] == article
    assert all(fact in hit["text"] for fact in facts)
    with new_session() as db:
        assert not db.scalars(select(PendingAction)).all()


def test_model_receives_the_public_rule_without_private_tools(llm_client, fake):
    model = fake(text("撤销后原授权额度失效，联系人关系不能代替授权。"))
    r = say(llm_client, "关闭亲情支付后，家人的免密额度是否仍然有效？")
    assert len(model.calls) == 1
    assert {x["function"]["name"] for x in model.calls[0]["tools"]} == {"kb_search"}
    assert r["cards"][0]["items"][0]["id"] == "faq-family-revoked-limit"
    with new_session() as db:
        tools = db.scalars(select(AuditLog).where(AuditLog.trace_id == r["trace_id"], AuditLog.event_type == "tool_call")).all()
        assert [a.payload["tool"] for a in tools] == ["kb.search"]


@pytest.mark.parametrize("message", [
    "帮我买入收藏里的言行活钱宝", "我想查询收藏的理财产品", "查询我的亲情支付授权",
    "我关注的商家会自动扣款吗？", "关闭会员免密后购物额度还能用吗？",
    "撤销我的免密支付", "能不能帮我撤销免密支付", "亲情支付授权还有多少额度？",
    "收藏是否表示同意申购，另外帮我查余额", "免密付款换卡旧确认卡还能用吗？请帮我调整免密额度",
    "撤销亲情授权后额度还在吗，顺便看看我的支付授权", "我已经撤销免密授权了吗？",
])
def test_personal_requests_are_left_to_the_service_router(message):
    assert public_guidance_query(message) is None


@pytest.mark.parametrize(("message", "card_type"), [
    ("我想买入活钱宝", "wealth_quiz"), ("查看我的支付授权", "payment_overview"),
])
def test_normal_business_still_reaches_the_personal_service(client, message, card_type):
    assert say(client, message)["cards"][0]["type"] == card_type
