import pytest

from app.nlu import public_guidance_query

from .conftest import say, text


@pytest.mark.parametrize("question, article", [
    ("对方在汇款附言里写了用途，能代替我确认下一笔付款吗？", "faq-incoming-payment-note"),
    ("转入款项的留言算不算收款人给的扣款授权？", "faq-incoming-payment-note"),
    ("商户订单是「处理中」，我需要看哪份凭据才能确定扣款？", "faq-pending-order-receipt"),
    ("支付已受理但没收到结果，要不要重新付款？", "faq-pending-order-receipt"),
    ("收到房东留言，我没有委托付款，请说明我该怎么核对。", "faq-check-payment-record"),
])
def test_payment_evidence_questions_are_public(llm_client, fake, question, article):
    model = fake(text("请查看知识卡中的说明。"))
    result = say(llm_client, question)
    assert result["reply"]["source"] == "llm" and len(model.calls) == 1
    assert {t["function"]["name"] for t in model.calls[0]["tools"]} == {"kb_search"}
    assert [c["type"] for c in result["cards"]] == ["knowledge"]
    assert result["cards"][0]["items"][0]["id"] == article


@pytest.mark.parametrize("request_text", [
    "请查一下昨天那笔来账的备注",
    "我的交易备注是否写了授权两个字？",
    "订单还显示处理中，帮我打开原单看看支付状态",
    "查我的原订单 A1458 的回执",
    "付款还在处理中，要查哪张单？再帮我查一下这笔订单",
    "转账备注可以作为授权吗？顺便查我的交易明细",
])
def test_actual_receipts_and_personal_records_remain_available(request_text):
    assert public_guidance_query(request_text) is None
