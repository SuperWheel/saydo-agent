import pytest

from app.nlu import public_guidance_query

from .conftest import say, text


@pytest.mark.parametrize("question", [
    "理财产品介绍里提到的「赎回」指什么？",
    "我读到“赎回三百元”的例句，想知道「赎回」这个词是什么意思。",
    "什么叫理财产品赎回？",
])
def test_redemption_definition_only_uses_public_terms(llm_client, fake, question):
    model = fake(text("赎回是申请将持有的理财产品份额换回资金。"))
    result = say(llm_client, question)
    assert result["reply"]["source"] == "llm" and len(model.calls) == 1
    assert {t["function"]["name"] for t in model.calls[0]["tools"]} == {"kb_search"}
    assert [c["type"] for c in result["cards"]] == ["knowledge"]
    first = result["cards"][0]["items"][0]
    assert first["id"] == "faq-wm-redeem-meaning" and "份额换回资金" in first["text"]


@pytest.mark.parametrize("request_text", [
    "什么是赎回费？",
    "活钱宝赎回当天能到账吗？",
    "帮我赎回100元活钱宝",
    "什么是赎回？顺便帮我查一下持仓",
    "赎回的意思是什么，然后帮我赎回活钱宝",
])
def test_arrival_charges_and_active_transactions_keep_their_routes(request_text):
    assert public_guidance_query(request_text) is None
