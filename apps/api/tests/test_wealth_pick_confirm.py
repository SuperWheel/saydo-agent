from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.clock import travel
from app.db import new_session
from app.models import ChatSession, PendingAction
from app.nlu import ordinal_indices, rule_intent

from .conftest import say, text, tool
from .test_wealth import assess, only, recommend_items, set_profile, strings


@pytest.fixture
def recommended(client):
    sid = assess(client)
    return sid, recommend_items(client, sid)


def proposal_count():
    with new_session() as db:
        return db.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.tool == "wealth.subscribe"))


def assert_expired(response):
    card = only(response)
    assert card["type"] == "notice" and card["level"] == "warning"
    assert "选项已经失效" in card["text"]


def test_compare_by_ordinal_waits_for_confirmation(client, recommended):
    sid, items = recommended
    first, second = items[:2]
    response = say(client, "第一个和第二个哪个好", sid)
    pick = only(response)
    assert pick["type"] == "clarify"
    assert pick["question"] == response["reply"]["text"] == f"你说的是这几款吗？第一个是{first['name']}，第二个是{second['name']}。"
    yes, no = pick["options"]
    assert yes["label"] == "是这几款，开始对比"
    pid = yes["selection"]["pid"]
    assert len(bytes.fromhex(pid)) == 6
    assert yes["selection"] == {"type": "wealth_pick_confirm", "op": "compare", "codes": [i["code"] for i in items[:2]], "pid": pid}
    assert yes["detail"] == "；".join(f"{i['name']}：{i['risk']}，{i['yield_label']}{i['yield']}" for i in items[:2])
    assert no == {"label": "不是，我重新说", "selection": {"type": "wealth_pick_confirm", "op": "cancel", "pid": pid}}
    confirmed = say(client, "", sid, selection=yes["selection"])
    comparison = only(confirmed)
    assert comparison["type"] == "wealth_compare" and comparison["products"] == [first["name"], second["name"]]
    for sentence in strings([pick, response["reply"], comparison, confirmed["reply"]]):
        assert all(word not in sentence for word in ("保本", "稳赚", "最好", "首选"))


def test_mixed_references_keep_wording_order_and_remove_duplicates(client, recommended):
    sid, items = recommended
    first, last = items[0], items[-1]
    pick = only(say(client, f"{last['code']}和第1款、最后一个对比一下", sid))
    assert ordinal_indices("第1款、最后一个") == [0, -1]
    assert pick["question"] == f"你说的是这几款吗？{last['name']}，第1款是{first['name']}。"
    assert pick["options"][0]["selection"]["codes"] == [last["code"], first["code"]]
    pick = only(say(client, "最后一个和第一个哪个好", sid))
    assert f"最后一个是{last['name']}" in pick["question"]
    duplicate = say(client, f"第一个和{first['code']}哪个好", sid)
    assert duplicate["cards"] == [] and "要对比哪几款？刚才展示的是" in duplicate["reply"]["text"]


def test_confirmation_lists_at_most_four_unique_products(client, recommended):
    sid, items = recommended
    codes = [code for code in ("WM01", "WM02", "WM03", "WM04", "WM05") if code != items[0]["code"]]
    pick = only(say(client, "第一个和" + "、".join(codes) + "对比一下", sid))
    assert pick["options"][0]["selection"]["codes"] == [items[0]["code"], *codes[:3]]


def test_subscribe_uses_saved_amount_once(client, recommended):
    sid, items = recommended
    first = items[0]
    pick = only(say(client, "买第一个，1万", sid))
    assert pick["type"] == "clarify" and pick["question"] == f"你要买的是这款吗？第一个是{first['name']}。"
    yes = pick["options"][0]
    assert yes["label"] == f"是这款，买{first['name']} 10,000.00 元"
    selection = yes["selection"]
    assert selection == {"type": "wealth_pick_confirm", "op": "subscribe", "codes": [first["code"]],
                         "pid": pick["options"][1]["selection"]["pid"]}
    assert proposal_count() == 0
    card = only(say(client, "改成9万", sid, selection={**selection, "amount": 90000, "amount_text": "9万"}))
    assert card["type"] == "confirm" and card["level"] == "RED" and card["amount"] == "10,000.00"
    assert card["fields"]["product"] == first["code"] and ["产品", first["name"]] in card["rows"]
    assert_expired(say(client, "", sid, selection=selection))
    assert proposal_count() == 1


@pytest.mark.parametrize("phrase,change", [
    ("买第一个，1万", "code"), ("买第一个，1万", "op"), ("第一个和第三个对比一下", "order"),
])
def test_mismatched_selection_is_consumed(client, recommended, phrase, change):
    sid, items = recommended
    selection = only(say(client, phrase, sid))["options"][0]["selection"]
    edits = {"code": {"codes": [items[1]["code"]]}, "op": {"op": "compare"},
             "order": {"codes": selection["codes"][::-1]}}
    assert_expired(say(client, "", sid, selection={**selection, **edits[change]}))
    assert_expired(say(client, "", sid, selection=selection))
    assert proposal_count() == 0


def test_expired_pick_cannot_propose(client, recommended):
    sid, _ = recommended
    selection = only(say(client, "买第一个，1万", sid))["options"][0]["selection"]
    travel(timedelta(minutes=30, seconds=1))
    assert_expired(say(client, "", sid, selection=selection))
    assert proposal_count() == 0


def test_old_card_cannot_confirm_or_cancel_replacement(client, recommended):
    sid, _ = recommended
    old = only(say(client, "买第一个，1万", sid))["options"]
    current = only(say(client, "买第一个，2万", sid))["options"][0]["selection"]
    assert old[0]["selection"]["pid"] != current["pid"]
    for option in old:
        assert_expired(say(client, "", sid, selection=option["selection"]))
        assert proposal_count() == 0
    card = only(say(client, "", sid, selection=current))
    assert card["type"] == "confirm" and card["amount"] == "20,000.00"
    assert proposal_count() == 1


def test_amount_must_come_from_original_request(client, recommended):
    sid, _ = recommended
    selection = only(say(client, "买第一个，1万", sid))["options"][0]["selection"]
    # 模拟暂存的工具金额和用户原话不符，即使点击时的消息包含该金额，也不能提议申购。
    with new_session() as db:
        session = db.get(ChatSession, sid)
        pending = {**session.state["wealth_pick_pending"], "amount_text": "2万"}
        session.state = {**session.state, "wealth_pick_pending": pending}
        db.commit()
    card = only(say(client, "2万", sid, selection=selection))
    assert card["type"] == "notice" and card["level"] == "warning"
    assert proposal_count() == 0


@pytest.mark.parametrize("phrase", ["第一个和第二个哪个好", "买第一个，1万"])
def test_cancel_asks_for_name(client, recommended, phrase):
    sid, _ = recommended
    yes, no = only(say(client, phrase, sid))["options"]
    r = say(client, "", sid, selection=no["selection"])
    card = only(r)
    assert card["type"] == "notice" and card["level"] == "info"
    assert "请直接说产品名" in r["reply"]["text"] == card["text"]
    assert_expired(say(client, "", sid, selection=yes["selection"]))
    assert proposal_count() == 0


def test_missing_or_out_of_range_recommendation(client):
    sid = assess(client)
    card = only(say(client, "第一个和第二个哪个好", sid))
    assert card["type"] == "notice" and "还没有给你推荐过产品" in card["text"]
    items = recommend_items(client, sid)
    for phrase in ("第一个和第五个哪个好", "买第12款", "买第六个"):
        card = only(say(client, phrase, sid))
        assert card["type"] == "notice" and f"刚才只推荐了 {len(items)} 款产品" in card["text"]


def test_named_comparison_is_immediate(client):
    card = only(say(client, "活钱宝和稳盈30天哪个好"))
    assert card["type"] == "wealth_compare"


@pytest.mark.parametrize("phrase,intent", [
    ("比较第一笔和第二笔交易明细", "bill_query"),
    ("比较第一季度和第二季度的收支统计", "bill_report"),
    ("比较第一个账户和第二个账户的交易明细", "bill_query"),
    ("最近买第六件衣服花了多少", "bill_query"),
])
def test_other_ordinals_keep_their_intent(phrase, intent):
    assert rule_intent(phrase).intent == intent


@pytest.mark.parametrize("phrase,op", [
    ("第一个和第二个哪个好", "compare"), ("买第一个，1万", "subscribe"),
    ("第二款买1万", "subscribe"), ("最后一个和第一个哪个好", "compare"),
])
def test_product_ordinals_keep_wealth_intent(phrase, op):
    intent = rule_intent(phrase)
    assert intent.intent == "wealth" and intent.slots["op"] == op


def test_comparison_question_with_ordinals_skips_faq(client, recommended):
    sid, items = recommended
    pick = only(say(client, "第一款和第二款有什么区别", sid))
    assert pick["type"] == "clarify"
    assert pick["options"][0]["selection"]["codes"] == [item["code"] for item in items[:2]]


def test_standalone_ordinal_explains_recommended_product_or_range(client, recommended):
    sid, items = recommended
    outside = only(say(client, "第五个", sid))
    assert outside["type"] == "notice" and f"只推荐了 {len(items)} 款" in outside["text"]
    for label, product in (("第二个", items[1]), ("第2款", items[1]), ("最后一个", items[-1])):
        info = only(say(client, label + "？", sid))
        assert info["type"] == "notice" and info["level"] == "info"
        assert f"{label}是{product['name']}。" in info["text"] and f"买{label} 1万" in info["text"]
    assert proposal_count() == 0


def test_pick_without_amount_asks_after_confirmation(client, recommended):
    sid, items = recommended
    yes = only(say(client, "买第一个", sid))["options"][0]
    assert yes["label"] == f"是这款，买{items[0]['name']}"
    r = say(client, "", sid, selection={**yes["selection"], "amount_text": "1万"})
    assert not r["cards"] and r["reply"]["text"].startswith("买多少？")
    card = only(say(client, "2万", sid))
    assert card["type"] == "confirm" and card["amount"] == "20,000.00" and card["fields"]["product"] == items[0]["code"]


def test_model_resolved_name_still_requires_ordinal_confirmation(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    fake(tool("wealth_subscribe_propose", product_text=items[-1]["name"], amount_text="9万"))
    pick = only(say(llm_client, "买第一个，1万", sid))
    assert pick["type"] == "clarify"
    assert pick["options"][0]["label"] == f"是这款，买{items[0]['name']} 10,000.00 元"
    assert proposal_count() == 0
    fake(tool("wealth_compare", products_text="活钱宝和稳盈30天"))
    pick = only(say(llm_client, "第一个和第三个对比一下", sid))
    assert pick["type"] == "clarify"
    assert pick["options"][0]["selection"]["codes"] == [items[0]["code"], items[2]["code"]]


@pytest.mark.parametrize("op", ["subscribe", "compare"])
def test_model_continuation_reissues_pick_until_clicked(llm_client, fake, op):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    if op == "subscribe":
        phrase = "买第一个，1万"
        call = tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="2万")
    else:
        phrase = "第一个和第二个哪个好"
        call = tool("wealth_compare", products_text="活钱宝和稳盈30天")
    fake(call)
    old = only(say(llm_client, phrase, sid))["options"][0]["selection"]
    model = fake(call)
    pick = only(say(llm_client, "继续", sid))
    assert model.calls and pick["type"] == "clarify"
    current = pick["options"][0]["selection"]
    assert old["pid"] != current["pid"] and old["codes"] == current["codes"]
    assert_expired(say(llm_client, "", sid, selection=old))
    assert proposal_count() == 0
    card = only(say(llm_client, "", sid, selection=current))
    if op == "subscribe":
        assert card["type"] == "confirm" and card["amount"] == "10,000.00"
    else:
        assert card["type"] == "wealth_compare" and card["products"] == [item["name"] for item in items[:2]]


def test_model_named_product_after_unconfirmed_pick(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万"))
    assert only(say(llm_client, "买第一个，1万", sid))["type"] == "clarify"
    fake(tool("wealth_subscribe_propose", product_text="活钱宝", amount_text="2万"))
    card = only(say(llm_client, "买活钱宝2万", sid))
    assert card["type"] == "confirm" and card["fields"]["product"] == "WM01" and card["amount"] == "20,000.00"


def test_model_amount_matches_requested_purchase_among_multiple_amounts(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    model = fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万"))
    pick = only(say(llm_client, "我有5万闲钱，买第一个1万", sid))
    assert model.calls and pick["type"] == "clarify" and "10,000.00 元" in pick["options"][0]["label"]
    card = only(say(llm_client, "", sid, selection=pick["options"][0]["selection"]))
    assert card["type"] == "confirm" and card["amount"] == "10,000.00"


def test_named_product_in_subscribe_skips_pick_confirmation(client, recommended):
    """申购时说出了产品名，就按产品名办，不出产品确认卡。"""
    sid, _ = recommended
    card = only(say(client, "买第一个活钱宝，1万", sid))
    assert card["type"] == "confirm" and card["fields"]["product"] == "WM01" and card["amount"] == "10,000.00"


def test_pick_confirmed_subscribe_resumes_after_assessment(client, recommended):
    """序号申购确认后发现测评已过期：出问卷，保存测评后接回原申购，金额仍按最初那句原话。"""
    from .conftest import confirm
    from .helpers import pass_auth
    from .test_wealth import C5, set_profile, submit

    sid, items = recommended
    set_profile(3, days_ago=400)  # 推荐之后测评过期
    pick = only(say(client, "买第一个，1万", sid))
    quiz = only(say(client, "", sid, selection=pick["options"][0]["selection"]))
    assert quiz["type"] == "wealth_quiz"
    card = only(submit(client, sid, quiz["qid"], C5))
    out = confirm(client, card).json()
    if out["status"] == "awaiting_auth":
        out = pass_auth(client, out["card"])
    assert out["status"] == "succeeded"
    purchase, = out["extra_cards"]
    assert purchase["type"] == "confirm" and purchase["amount"] == "10,000.00"
    assert purchase["fields"]["product"] == items[0]["code"]


def test_named_purchase_amount_answer_supersedes_old_pick(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万"))
    old = only(say(llm_client, "买第一个，1万", sid))["options"][0]["selection"]
    fake(tool("wealth_subscribe_propose", product_text="活钱宝"), text("买多少？"))
    assert "买多少" in say(llm_client, "买活钱宝", sid)["reply"]["text"]
    fake(tool("wealth_subscribe_propose", product_text="活钱宝", amount_text="2万"))
    proposal = only(say(llm_client, "2万", sid))
    assert proposal["type"] == "confirm" and proposal["fields"]["product"] == "WM01"
    assert proposal["amount"] == "20,000.00"
    assert_expired(say(llm_client, "", sid, selection=old))


def test_named_compare_invalidates_old_purchase_pick(client, recommended):
    sid, _ = recommended
    old = only(say(client, "买第一个，1万", sid))["options"][0]["selection"]
    assert only(say(client, "活钱宝和稳盈30天哪个好", sid))["type"] == "wealth_compare"
    assert_expired(say(client, "", sid, selection=old))
    assert proposal_count() == 0


@pytest.mark.parametrize("minutes", [29, 31])
def test_continue_uses_original_pick_deadline(llm_client, fake, minutes):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    call = tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万")
    fake(call)
    old = only(say(llm_client, "买第一个，1万", sid))["options"][0]["selection"]
    travel(timedelta(minutes=minutes))
    fake(call)
    replay = say(llm_client, "继续", sid)
    if minutes == 29:
        current = only(replay)["options"][0]["selection"]
        assert old["pid"] != current["pid"]
        travel(timedelta(minutes=2))
        assert_expired(say(llm_client, "", sid, selection=current))
    else:
        assert_expired(replay)
    with new_session() as db:
        assert "wealth_pick_pending" not in db.get(ChatSession, sid).state
    assert proposal_count() == 0


@pytest.mark.parametrize("phrase,expected", [
    ("比较第一个和第二个商户的交易明细", "bill_query"),
    ("第一种和第二种还款方式有什么区别", "faq"),
    ("第一种和第二种转账方式有什么区别", "faq"),
    ("比较第一个和第二个账单", "bill_query"),
    ("比较第一个和第二个订阅", "sub"),
    ("第一种和第二种银行卡有什么区别", "faq"),
])
def test_other_domain_comparisons_match_main(phrase, expected):
    # 来自 main (2884f3b) 的 rule_intent 实际输出。
    assert rule_intent(phrase).intent == expected


def test_mixed_comparison_carries_distinct_count_through_confirmation(client):
    set_profile(4)
    rec = say(client, "推荐理财，拟投20000元，保留0元，365天后用款")
    sid, first = rec["session_id"], only(rec)["items"][0]["code"]
    others = [code for code in ("WM01", "WM02", "WM03", "WM04", "WM05") if code != first][:4]
    pick = only(say(client, "第一个和" + "、".join([*others, others[0]]) + "对比一下", sid))
    selected = pick["options"][0]["selection"]
    assert selected["codes"] == [first, *others[:3]]
    assert "5 款" in pick["question"] and "前 4 款" in pick["question"]
    result = say(client, "", sid, selection=selected)
    card = only(result)
    assert card["codes"] == selected["codes"]
    assert "提到了 5 款，只对比了前 4 款" in card["reply"] == result["reply"]["text"]


def test_amount_question_wins_when_legacy_session_also_has_pick(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万"))
    only(say(llm_client, "买第一个，1万", sid))
    with new_session() as db:
        session = db.get(ChatSession, sid)
        session.state = {**session.state, "pending_question": {"kind": "wealth", "op": "subscribe", "code": "WM01"}}
        db.commit()
    fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="2万"))
    card = only(say(llm_client, "2万", sid))
    assert card["type"] == "confirm" and card["fields"]["product"] == "WM01"
    assert card["amount"] == "20,000.00"


def test_named_request_invalidates_pick_before_model_reply(llm_client, fake):
    sid = assess(llm_client)
    items = recommend_items(llm_client, sid)
    fake(tool("wealth_subscribe_propose", product_text=items[0]["name"], amount_text="1万"))
    old = only(say(llm_client, "买第一个，1万", sid))["options"][0]["selection"]
    fake(text("买多少？"))
    assert say(llm_client, "买活钱宝", sid)["reply"]["text"] == "买多少？"
    assert_expired(say(llm_client, "", sid, selection=old))
    assert proposal_count() == 0


_LINGQUAN_NAMES = {"WM016": "言行灵泉日开9号（虚构）", "WM026": "言行灵泉日开19号（虚构）"}


def _add_lingquan_holdings():
    from app.clock import now
    from app.core_mock import wealth as wm
    from app.models import WealthHolding, WealthProduct
    from app.tools import wealth

    principal = 123_456
    with new_session() as db:
        for code in _LINGQUAN_NAMES:
            product = db.get(WealthProduct, code)
            purchased_at = now() - timedelta(days=1)
            units = wm.units_for(principal - wm.bp_of(principal, product.sub_fee_bp),
                                 wealth.nav(product, purchased_at.date()))
            db.add(WealthHolding(user_id=1, product_code=code, purchased_at=purchased_at,
                                 units_c=units, principal_fen=principal, matures_on=None))
        db.commit()


def _assert_lingquan_pick(response):
    card = only(response)
    assert card["type"] == "clarify"
    assert len(card["options"]) == len(_LINGQUAN_NAMES)
    assert {opt["selection"]["code"]: opt["label"] for opt in card["options"]} == _LINGQUAN_NAMES
    return card


def _redeem_selection(card, code):
    options = {opt["selection"]["code"]: opt["selection"] for opt in card["options"]}
    assert code in options
    selection = options[code]
    assert selection["pid"]
    assert selection == {"type": "wealth_pick_confirm", "op": "redeem", "pid": selection["pid"], "code": code}
    return selection


def _start_lingquan_pick(client, phrase="赎回灵泉 100"):
    _add_lingquan_holdings()
    response = say(client, phrase)
    return response["session_id"], _redeem_selection(_assert_lingquan_pick(response), "WM016")


def _assert_redeem_100(response, name):
    card = only(response)
    assert card["type"] == "confirm" and card["level"] == "RED"
    assert ["产品", name] in card["rows"]
    assert ["赎回金额", "¥100.00"] in card["rows"]


def _pending_action_count():
    with new_session() as db:
        return db.scalar(select(func.count()).select_from(PendingAction))


def test_redeem_multi_hit_pick_uses_original_amount(client):
    sid, selection = _start_lingquan_pick(client)
    _assert_redeem_100(say(client, "", sid, selection=selection), _LINGQUAN_NAMES["WM016"])


def test_redeem_zero_hit_pick_uses_original_amount(client):
    response = say(client, "赎回远见精选 100")
    card = only(response)
    assert card["type"] == "clarify" and "没有找到对应的持仓" in card["question"]
    selection = _redeem_selection(card, "WM01")
    result = say(client, "", response["session_id"], selection=selection)
    _assert_redeem_100(result, "言行活钱宝（虚构）")


def test_redeem_pick_without_amount_asks_then_resumes(client):
    sid, selection = _start_lingquan_pick(client, "赎回灵泉")
    result = say(client, "", sid, selection=selection)
    assert result["cards"] == [] and _pending_action_count() == 0
    assert "赎回多少" in result["reply"]["text"]
    assert f"{_LINGQUAN_NAMES['WM016']}当前可赎回约" in result["reply"]["text"]
    _assert_redeem_100(say(client, "100 元", sid), _LINGQUAN_NAMES["WM016"])


def test_redeem_pick_rejects_code_outside_candidates(client):
    sid, selection = _start_lingquan_pick(client)
    assert_expired(say(client, "", sid, selection={**selection, "code": "WM01"}))
    assert _pending_action_count() == 0


def test_redeem_pick_ignores_client_amount(client):
    sid, selection = _start_lingquan_pick(client)
    result = say(client, "", sid, selection={**selection, "amount_text": "200"})
    _assert_redeem_100(result, _LINGQUAN_NAMES["WM016"])


def test_redeem_pick_cannot_cross_sessions(client):
    sid, selection = _start_lingquan_pick(client)
    other_sid = say(client, "赎回远见精选 100")["session_id"]
    assert other_sid != sid
    assert_expired(say(client, "", other_sid, selection=selection))
    assert _pending_action_count() == 0


def test_redeem_pick_expires_after_thirty_minutes(client):
    from app.clock import now

    sid, selection = _start_lingquan_pick(client)
    with new_session() as db:
        session = db.get(ChatSession, sid)
        pending = {**session.state["wealth_redeem_pick_pending"],
                   "at": (now() - timedelta(minutes=30, seconds=1)).isoformat()}
        session.state = {**session.state, "wealth_redeem_pick_pending": pending}
        db.commit()
    assert_expired(say(client, "", sid, selection=selection))
    assert _pending_action_count() == 0


def test_redeem_pick_replay_creates_only_one_action(client):
    sid, selection = _start_lingquan_pick(client)
    assert _pending_action_count() == 0
    _assert_redeem_100(say(client, "", sid, selection=selection), _LINGQUAN_NAMES["WM016"])
    assert_expired(say(client, "", sid, selection=selection))
    assert _pending_action_count() == 1


def test_redeem_pick_rechecks_holding_before_proposing(client):
    from app.models import WealthHolding

    sid, selection = _start_lingquan_pick(client)
    with new_session() as db:
        holding = db.scalars(select(WealthHolding).where(
            WealthHolding.user_id == 1, WealthHolding.product_code == "WM016")).one()
        holding.status = "redeemed"
        db.commit()
    card = only(say(client, "", sid, selection=selection))
    assert card["type"] == "notice" and "当前无法赎回" in card["text"]
    assert _pending_action_count() == 0


def _redeem_tool_outcomes(client, response):
    audit = client.get(f"/admin/audit?trace_id={response['trace_id']}")
    assert audit.status_code == 200, audit.text
    return [(event["payload"]["status"], event["payload"]["card"])
            for event in audit.json()
            if event["event"] == "tool_call" and event["payload"]["tool"] == "wealth.redeem_propose"]


def test_model_redeem_accepts_short_name_and_user_amount(llm_client, fake):
    _add_lingquan_holdings()
    fake(tool("wealth_redeem_propose", product_text="灵泉9号", amount_text="100"))
    result = say(llm_client, "赎回灵泉9号 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("pending_confirmation", "confirm")]
    _assert_redeem_100(result, _LINGQUAN_NAMES["WM016"])


def test_model_redeem_rejects_issue_number_as_amount(llm_client, fake):
    _add_lingquan_holdings()
    fake(tool("wealth_redeem_propose", product_text="灵泉9号", amount_text="9"))
    result = say(llm_client, "赎回灵泉9号 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("amount_not_from_user", "notice")]
    card = only(result)
    assert card["type"] == "notice" and card["level"] == "warning"
    assert "请再说一下要赎回多少" in card["text"]
    assert _pending_action_count() == 0


def test_model_redeem_cannot_choose_for_ambiguous_user(llm_client, fake):
    _add_lingquan_holdings()
    fake(tool("wealth_redeem_propose", product_text="言行灵泉日开9号", amount_text="100"))
    result = say(llm_client, "赎回灵泉 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("need_redeem_pick", "clarify")]
    _assert_lingquan_pick(result)
    assert _pending_action_count() == 0


def test_model_redeem_same_batch_cannot_bypass_pick(llm_client, fake):
    _add_lingquan_holdings()
    reply = tool("wealth_redeem_propose", product_text="灵泉", amount_text="100")
    followup = tool("wealth_redeem_propose", product_text="灵泉日开9号", amount_text="100").tool_calls[0]
    followup.id = "call_2"
    reply.tool_calls.append(followup)
    fake(reply)
    result = say(llm_client, "赎回灵泉 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("need_redeem_pick", "clarify"), ("need_redeem_pick", None)]
    _assert_lingquan_pick(result)
    assert _pending_action_count() == 0


def test_model_redeem_cannot_swap_user_product(llm_client, fake):
    from .test_wealth import _add_redeem_holding

    _add_redeem_holding("WM026")
    fake(tool("wealth_redeem_propose", product_text="灵泉19号", amount_text="100"))
    result = say(llm_client, "赎回灵泉9号 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("need_redeem_pick", "clarify")]
    card = only(result)
    assert card["type"] == "clarify" and "没有找到对应的持仓" in card["question"]
    _redeem_selection(card, "WM026")
    assert _pending_action_count() == 0

    _add_redeem_holding("WM016")
    fake(tool("wealth_redeem_propose", product_text="灵泉日开19号", amount_text="100"))
    result = say(llm_client, "赎回灵泉9号 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("pending_confirmation", "confirm")]
    _assert_redeem_100(result, _LINGQUAN_NAMES["WM016"])


def test_model_redeem_all_is_ignored_for_pick(llm_client, fake):
    _add_lingquan_holdings()
    fake(tool("wealth_redeem_propose", product_text="灵泉", amount_text="100", redeem_all=True))
    result = say(llm_client, "赎回灵泉 100")
    assert _redeem_tool_outcomes(llm_client, result) == [("need_redeem_pick", "clarify")]
    selection = _redeem_selection(_assert_lingquan_pick(result), "WM016")
    assert _pending_action_count() == 0

    picked = say(llm_client, "", result["session_id"], selection=selection)
    _assert_redeem_100(picked, _LINGQUAN_NAMES["WM016"])


def test_redeem_amount_masks_series_name_and_unknown_code(client):
    from .test_wealth import _add_redeem_holding

    _add_redeem_holding("WM317")
    _assert_redeem_100(say(client, "赎回四季配置 100元"), "言行四季配置日开15号（虚构）")

    result = say(client, "赎回WM999 100元")
    card = only(result)
    assert card["type"] == "clarify" and "没有找到对应的持仓" in card["question"]
    selection = _redeem_selection(card, "WM01")
    picked = say(client, "", result["session_id"], selection=selection)
    _assert_redeem_100(picked, "言行活钱宝（虚构）")


def test_redeem_issue_with_preceding_space_matches_whole_number(client):
    from .test_wealth import _add_redeem_holding

    _add_redeem_holding("WM026")
    card = only(say(client, "赎回灵泉 9号 100元"))
    assert card["type"] == "clarify" and "没有找到对应的持仓" in card["question"]
    assert {option["selection"]["code"] for option in card["options"]} == {"WM01", "WM06", "WM026"}
    assert _pending_action_count() == 0

    _add_redeem_holding("WM016")
    _assert_redeem_100(say(client, "赎回灵泉 9号 100元"), _LINGQUAN_NAMES["WM016"])


def test_model_redeem_continue_reissues_pick_and_expires_old_pid(llm_client, fake):
    fake(tool("wealth_redeem_propose", product_text="灵泉", amount_text="100"))
    sid, old = _start_lingquan_pick(llm_client)

    fake(tool("wealth_redeem_propose", product_text="言行灵泉日开9号", amount_text="100"))
    result = say(llm_client, "继续", sid)
    assert _redeem_tool_outcomes(llm_client, result) == [("need_redeem_pick", "clarify")]
    current = _redeem_selection(_assert_lingquan_pick(result), "WM016")
    assert current["pid"] != old["pid"]
    assert_expired(say(llm_client, "", sid, selection=old))
    assert _pending_action_count() == 0

    _assert_redeem_100(say(llm_client, "", sid, selection=current), _LINGQUAN_NAMES["WM016"])


def test_redeem_zero_hit_pick_retires_previous_amount_question(client):
    result = say(client, "赎回活钱宝")
    sid = result["session_id"]
    assert result["cards"] == [] and "赎回多少" in result["reply"]["text"]

    card = only(say(client, "赎回远见精选", sid))
    assert card["type"] == "clarify" and "没有找到对应的持仓" in card["question"]
    result = say(client, "100", sid)
    assert all(card["type"] != "confirm" for card in result["cards"]), result["cards"]
    assert _pending_action_count() == 0
