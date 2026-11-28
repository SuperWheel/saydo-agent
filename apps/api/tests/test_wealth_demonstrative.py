import pytest

from app.nlu import rule_intent

from .conftest import say, text, tool
from .test_wealth import assess, only
from .test_wealth_pick_confirm import proposal_count

_RECOMMEND = "推荐理财，拟投20000元，保留0元，365天后用款"
_COMPARE = "帮我对比一下这两个产品"


def _recommend(client, fake=None):
    sid = assess(client)
    if fake:
        fake(tool("wealth_recommend"), text("请查看理财推荐卡。"))
    card = only(say(client, _RECOMMEND, sid))
    assert card["type"] == "wealth_recommend"
    assert len(card["items"]) == 3
    return sid, card["items"]


def _selection(response, codes, op="compare"):
    card = only(response)
    assert card["type"] == "clarify"
    selection = card["options"][0]["selection"]
    assert selection == {"type": "wealth_pick_confirm", "op": op, "codes": codes, "pid": selection["pid"]}
    return card, selection


def test_recommendation_demonstrative_compares_only_after_confirmation(client):
    sid, items = _recommend(client)
    codes = [p["code"] for p in items[:2]]
    card, selection = _selection(say(client, _COMPARE, sid), codes)
    assert all(p["name"] in card["question"] for p in items[:2])
    assert items[2]["name"] not in card["question"]
    compared = only(say(client, "", sid, selection=selection))
    assert compared["type"] == "wealth_compare" and compared["codes"] == codes


@pytest.mark.parametrize("phrase,count", [
    ("这两款有什么区别", 2), ("这俩哪个好", 2), ("对比上面两个", 2),
    ("对比刚才那两个", 2), ("前两个哪个好", 2), ("对比这三个", 3),
    ("这几个有什么区别", 3), ("比较这几款", 3), ("对比它们", 3), ("比较这些", 3),
])
def test_comparison_variants_use_recommendation_order(client, phrase, count):
    sid, items = _recommend(client)
    _selection(say(client, phrase, sid), [p["code"] for p in items[:count]])


def test_latest_comparison_overrides_recommendation_for_demonstratives(client):
    sid, items = _recommend(client)
    codes = [items[2]["code"], items[0]["code"]]
    compared = only(say(client, "对比" + "和".join(codes), sid))
    assert compared["type"] == "wealth_compare" and compared["codes"] == codes
    _, selection = _selection(say(client, "比较它们", sid), codes)
    assert only(say(client, "", sid, selection=selection))["codes"] == codes
    # 数组内再用序号挑选暂不支持，不能误买原推荐里的第一款。
    out = say(client, "买这两个里的第一个", sid)
    assert all(c["type"] not in ("confirm", "clarify") for c in out["cards"])
    assert proposal_count() == 0


def test_group_reference_supports_four_products(client):
    codes = ["WM04", "WM03", "WM02", "WM01"]
    compared = say(client, "对比" + "、".join(codes))
    assert only(compared)["codes"] == codes
    _selection(say(client, "比较这四款", compared["session_id"]), codes)


def test_mixed_comparison_keeps_explicit_name_and_first_mentions(client):
    sid, items = _recommend(client)
    codes = [p["code"] for p in items[:2]]
    _selection(say(client, "这两个和年年盈365天对比一下", sid), codes + ["WM03"])
    assert only(say(client, "比较这几个、活钱宝和稳盈30天", sid))["type"] == "wealth_compare"


def test_missing_or_out_of_range_products_give_text_guidance(client):
    empty = say(client, _COMPARE)
    assert empty["cards"] == [] and "还没有给你展示" in empty["reply"]["text"]
    sid, _ = _recommend(client)
    too_many = say(client, "对比这四个", sid)
    assert too_many["cards"] == [] and "只展示了 3 款" in too_many["reply"]["text"]


@pytest.mark.parametrize("phrase", ["这两个人都转500", "给这两个人都转500", "帮我对比这两个信用卡产品"])
def test_non_wealth_request_is_not_hijacked_after_recommendation(client, phrase):
    sid, _ = _recommend(client)
    assert rule_intent(phrase, wealth_context=True).intent != "wealth"
    out = say(client, phrase, sid)
    assert all(c["type"] != "wealth_compare" and not any(
        option["selection"]["type"] == "wealth_pick_confirm" for option in c.get("options", [])
    ) for c in out["cards"])


def test_bare_reference_requires_latest_card_to_be_wealth(client):
    sid, items = _recommend(client)
    assert only(say(client, "我还有多少钱", sid))["type"] == "balance"
    assert say(client, "对比它们", sid)["cards"] == []
    _selection(say(client, _COMPARE, sid), [p["code"] for p in items[:2]])


def test_multi_product_subscription_requires_one_named_product(client):
    sid, _ = _recommend(client)
    out = say(client, "这两个各买1万", sid)
    assert out["cards"] == [] and "每次只能申购一款" in out["reply"]["text"]
    assert proposal_count() == 0
    assert only(say(client, "买这两个里的活钱宝1万", sid))["type"] == "confirm"


def test_model_cannot_replace_demonstrative_products_or_amount(llm_client, fake):
    sid, items = _recommend(llm_client, fake)
    fake(tool("wealth_compare", products_text="年年盈365天和活钱宝"))
    _selection(say(llm_client, "这两款有什么区别", sid), [p["code"] for p in items[:2]])
    fake(tool("wealth_subscribe_propose", product_text=items[-1]["name"], amount_text="9万"))
    card, selection = _selection(say(llm_client, "买前一款理财产品，1万", sid), [items[0]["code"]], "subscribe")
    assert "10,000.00 元" in card["options"][0]["label"]
    assert proposal_count() == 0
    proposal = only(say(llm_client, "2万", sid, selection=selection))
    assert proposal["type"] == "confirm" and proposal["amount"] == "10,000.00"
    assert proposal["fields"]["product"] == items[0]["code"]


def test_model_missing_reference_gives_guidance_without_a_card(llm_client, fake):
    fake(tool("wealth_compare", products_text="稳盈30天和活钱宝"))
    out = say(llm_client, _COMPARE)
    assert out["cards"] == [] and "还没有给你展示" in out["reply"]["text"]


def test_model_cannot_turn_transfer_reference_into_wealth_comparison(llm_client, fake):
    sid, _ = _recommend(llm_client, fake)
    fake(tool("wealth_compare", products_text="稳盈30天和活钱宝"), text("请说出收款人姓名。"))
    out = say(llm_client, "这两个人都转500", sid)
    assert out["cards"] == [] and "收款人姓名" in out["reply"]["text"]


# ---------- 从末尾数、倒数、修饰语交给模型 ----------

@pytest.mark.parametrize("phrase", ["给我比较一下后两个理财产品", "比较最后两个", "对比后两款", "对比后俩", "比较倒数两个"])
def test_tail_references_pick_last_products(client, phrase):
    sid, items = _recommend(client)
    card, _ = _selection(say(client, phrase, sid), [p["code"] for p in items[1:]])
    assert items[0]["name"] not in card["question"]


@pytest.mark.parametrize("phrase,picked", [
    ("给我比较一下第一个和第三个理财产品", (0, 2)), ("倒数第二个和第一个哪个好", (1, 0)), ("对比第一个和最后一个", (0, 2)),
])
def test_ordinal_pairs_include_counting_from_end(client, phrase, picked):
    sid, items = _recommend(client)
    card, _ = _selection(say(client, phrase, sid), [items[i]["code"] for i in picked])
    if "倒数" in phrase:
        assert f"倒数第二个是{items[1]['name']}" in card["question"]


@pytest.mark.parametrize("phrase", ["然后两个都买", "后两个月的账单", "这两个月花了多少", "对比收益最高的那两个", "买稳一点的那款"])
def test_non_positional_phrases_are_not_card_references(phrase):
    assert rule_intent(phrase, wealth_context=True).intent != "wealth"


def test_unresolved_comparison_lists_shown_products(client):
    sid, items = _recommend(client)
    out = say(client, "对比两个理财产品", sid)
    assert out["cards"] == []
    assert all(p["name"] in out["reply"]["text"] for p in items)
    assert "「第一个和第三个」「后两个」" in out["reply"]["text"]


def _fast_path_on(monkeypatch):
    from app.agent import loop
    monkeypatch.setattr(loop, "FAST_INTENTS", set(loop.WORKFLOW_TOOLS))


def test_workflow_only_takes_resolvable_comparisons(llm_client, fake, monkeypatch):
    sid, items = _recommend(llm_client, fake)
    llm = fake(tool("wealth_compare", products_text=f"{items[0]['name']}和{items[2]['name']}"))
    _fast_path_on(monkeypatch)
    # 规则认得出：快速流程直接出确认卡，不调模型
    _selection(say(llm_client, "对比后两个", sid), [p["code"] for p in items[1:]])
    assert llm.calls == []
    # 规则认不出：交给模型，不用模板回绝
    card, selection = _selection(say(llm_client, "对比一下收益最高的那两个", sid), [items[0]["code"], items[2]["code"]])
    assert len(llm.calls) == 1
    assert "要对比哪" not in card["question"]
    compared = only(say(llm_client, "", sid, selection=selection))
    assert compared["type"] == "wealth_compare" and compared["codes"] == [items[0]["code"], items[2]["code"]]


def test_model_resolved_subscription_confirms_product_and_keeps_user_amount(llm_client, fake):
    sid, items = _recommend(llm_client, fake)
    fake(tool("wealth_subscribe_propose", product_text=items[2]["name"], amount_text="9万"))
    card, selection = _selection(say(llm_client, "收益最稳的那款买1万", sid), [items[2]["code"]], "subscribe")
    assert card["question"].startswith("你要买的是这款吗？") and "10,000.00 元" in card["options"][0]["label"]
    assert proposal_count() == 0
    proposal = only(say(llm_client, "", sid, selection=selection))
    assert proposal["type"] == "confirm" and proposal["amount"] == "10,000.00"
    assert proposal["fields"]["product"] == items[2]["code"]


def test_model_resolved_subscription_takes_amount_from_later_clause(llm_client, fake):
    """DeepSeek 实测：「买」后面是对产品的描述，金额在逗号后，确认后不能再追问「买多少」。"""
    sid, items = _recommend(llm_client, fake)
    fake(tool("wealth_subscribe_propose", product_text=items[2]["name"], amount_text="1万"))
    card, selection = _selection(say(llm_client, "买收益最高的那个，1万", sid), [items[2]["code"]], "subscribe")
    assert "10,000.00 元" in card["options"][0]["label"]
    proposal = only(say(llm_client, "", sid, selection=selection))
    assert proposal["type"] == "confirm" and proposal["amount"] == "10,000.00"


def test_model_copying_description_gets_shown_products_not_rejection(llm_client, fake):
    """DeepSeek 实测：模型有时把「收益最高的那个」原样当产品名，不能回「没有找到这款产品」。"""
    sid, items = _recommend(llm_client, fake)
    llm = fake(tool("wealth_subscribe_propose", product_text="收益最高的那个", amount_text="1万"), text("要买哪一款？"))
    out = say(llm_client, "买收益最高的那个，1万", sid)
    assert "没有找到" not in out["reply"]["text"]
    assert all(c["type"] not in ("confirm", "clarify", "notice") for c in out["cards"])
    tool_result = [m["content"] for m in llm.calls[-1]["messages"] if m.get("role") == "tool"][-1]
    assert "刚才展示的是第1个" + items[0]["name"] in tool_result
    assert proposal_count() == 0


def test_named_products_from_user_skip_model_confirmation(llm_client, fake):
    fake(tool("wealth_compare", products_text="活钱宝和稳盈30天"), text("请看对比卡。"))
    compared = only(say(llm_client, "活钱宝和稳盈30天哪个好"))
    assert compared["type"] == "wealth_compare"
