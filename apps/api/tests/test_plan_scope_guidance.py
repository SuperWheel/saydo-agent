import pytest

from app.nlu import public_guidance_query

from .conftest import say, text, tool


@pytest.mark.parametrize("question", [
    "定时购物约好每件最多80元，店家的报价现在是85元，到期能不能自动付？",
    "商家给购物计划换了收件人，该计划是否仍能按原授权执行？",
    "原计划的收货对象变了，还要不要重新授权？",
    "预约下单时的预算是九十元，最终报价低于上限能直接付款吗？",
])
def test_plan_scope_questions_reach_model_with_public_terms(llm_client, fake, question):
    model = fake(text("请核对知识卡上的签约条件。"))
    result = say(llm_client, question)
    assert result["reply"]["source"] == "llm" and len(model.calls) == 1
    assert {t["function"]["name"] for t in model.calls[0]["tools"]} == {"kb_search"}
    assert [card["type"] for card in result["cards"]] == ["knowledge"]
    primary = result["cards"][0]["items"][0]
    assert primary["id"] == "faq-shopping-plan-scope"
    assert all(term in primary["text"] for term in ("预算上限", "收货对象", "暂停付款", "重新授权", "含上限"))


@pytest.mark.parametrize("request_text", [
    "查一下我的购物计划收件人有没有换，看看订单状态",
    "定时购物可能超过预算，能否帮我查这笔订单什么时候付款？",
    "请把购物计划的收货人改成爸爸，是否需要重签？",
    "帮我订明天的花，预算八十元，可以吗？",
    "定时购物计划涨价后还能付款吗？另外我有多少余额？",
    "取消预算八十元的下单计划",
])
def test_user_requests_remain_available_to_normal_routes(request_text):
    assert public_guidance_query(request_text) is None


def test_real_order_overview_can_still_read_personal_orders(llm_client, fake):
    model = fake(tool("automation_list"), text("可以在卡片上查看现有订单。"))
    result = say(llm_client, "查一下我有哪些购物订单和进行中的计划")
    assert "automation_list" in {t["function"]["name"] for t in model.calls[0]["tools"]}
    assert "knowledge" not in [c["type"] for c in result["cards"]]
    assert any(c["type"] == "automation" for c in result["cards"])
