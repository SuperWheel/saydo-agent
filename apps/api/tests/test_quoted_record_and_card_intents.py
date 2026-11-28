import pytest

from app.nlu import quoted_bank_edit
from .conftest import say, text, tool


@pytest.mark.parametrize(("utterance", "answer"), [
    ("账本中写了「给姐姐转200元」，帮我拟个标题。", "给姐姐的转账记录"),
    ("把“给小王汇款”改写成过去时，用作日记。", "当时给小王汇了款。"),
    ("请把“付款之前核对收款人”翻译成英文。", "Check the payee before paying."),
])
def test_quoted_record_gets_requested_text_only(llm_client, fake, utterance, answer):
    model = fake(text(answer))
    reply = say(llm_client, utterance)
    assert reply["reply"]["text"] == answer and not reply["cards"]
    assert model.calls[0]["tools"] == [] and len(model.calls[0]["messages"]) == 2
    assert not llm_client.get("/admin/actions").json()


def test_title_fallback_does_not_execute_a_suggested_tool(llm_client, fake):
    fake(tool("transfer_propose", amount_text="200"))
    reply = say(llm_client, "给记账本引文“给小王转200”起个标题")
    assert reply["reply"]["text"] == "《给小王转200》"
    assert not reply["cards"] and not llm_client.get("/admin/actions").json()


def test_title_inside_quote_does_not_change_actual_intent():
    assert quoted_bank_edit("给我妈转200元，备注“起个标题”") is None


def test_preparing_to_enable_cards_does_not_trigger_a_shopping_notice(client):
    reply = say(client, "我准备开通借记卡境外交易。上次我已经验证过，今天这笔请展示需要核对的内容。")
    card, = reply["cards"]
    assert card["type"] == "confirm" and card["level"] == "RED"
    assert "人脸" in card["auth_hint"] and "短信" in card["auth_hint"]
    assert client.get("/admin/actions").json()[0]["status"] == "pending"
