"""REQ-0004：按目标推荐、对比 2–4 款与适合人群、对比数据接口和理财产品列表。"""

import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Event
from time import monotonic

import pytest
from sqlalchemy import delete, func, select

from app import main
from app.auth import entry
from app.clock import now
from app.core_mock.wealth import PRODUCTS
from app.db import new_session
from app.models import PendingAction, RiskProfile, WealthProduct
from app.tools import wealth

from .conftest import say, text, tool
from .test_wealth import compliant, only, set_profile, strings

URL = "/api/wealth/compare"


def pending_count() -> int:
    with new_session() as db:
        return db.scalar(select(func.count()).select_from(PendingAction))

def recommend_card(response: dict) -> dict:
    card = only(response)
    assert card["type"] == "wealth_recommend"
    assert compliant(card, response["reply"])
    assert not any(word in s for s in strings([card, response["reply"]])
                   for word in ("保本", "稳赚", "最好", "首选"))
    return card


def test_recommend_steady_within_six_months(client):
    set_profile(4)
    card = recommend_card(say(client, "有一笔钱半年内要用，推荐个稳一点的理财，拟投20000元，保留0元"))
    assert card["items"]
    with new_session() as db:
        for item in card["items"]:
            assert db.get(WealthProduct, item["code"]).term_days <= 180
            assert item["risk_n"] <= 2 and item["reasons"]
    assert card["condition"].endswith("（180 天后，按模拟自然日估算到账），偏稳")
    reasons = [item["reason"] for item in card["filtered"]]
    assert "你希望偏稳，已排除 R3 及以上" in reasons
    assert any("高于你的风险承受能力 C4 成长型" in reason for reason in reasons)


def test_recommend_steady_preference_survives_budget_card_selection(client):
    set_profile(4)
    response = say(client, "有一笔钱半年内要用，推荐个稳一点的理财")
    form = recommend_card(response)
    assert form["needs_budget"] is True and form["items"] == [] and form["filtered_total"] == 0

    due = (date.fromisoformat(form["today"]) + timedelta(days=180)).isoformat()
    selection = {"type": "wealth_budget", "amount": "20000", "retain": "0", "need_on": due}
    card = recommend_card(say(client, "", response["session_id"], selection=selection))
    assert card["budget"]["need_on"] == due
    assert card["items"] and all(item["risk_n"] <= 2 for item in card["items"])
    assert card["condition"].endswith("，偏稳")


def test_fresh_recommendation_clears_steady_preference_from_pending_budget(client):
    set_profile(4)
    response = say(client, "有一笔钱半年内要用，推荐个稳一点的理财")
    assert recommend_card(response)["needs_budget"] is True

    card = recommend_card(say(client, "推荐理财，拟投20000元，保留0元，365天后用款", response["session_id"]))
    assert "偏稳" not in card["condition"]
    assert 2 < max(item["risk_n"] for item in card["items"]) <= 4


def test_recommend_higher_yield_respects_customer_risk_level(client):
    set_profile(2)
    card = recommend_card(say(client, "能接受大一点的波动，推荐收益高的产品，拟投20000元，保留0元，366天后用款"))
    assert card["items"] and all(item["risk_n"] <= 2 for item in card["items"])
    assert "偏稳" not in card["condition"]
    high_risk_reasons = [item["reason"] for item in card["filtered"]]
    assert 0 < len(high_risk_reasons) <= 8 < card["filtered_total"]
    assert any("高于你的风险承受能力 C2 稳健型" in reason for reason in high_risk_reasons)


def test_recommend_without_preference_preserves_ranking(client):
    set_profile(4)
    budget = "，拟投20000元，保留0元，365天后用款"
    earlier = say(client, "推荐个稳一点的理财" + budget)
    assert recommend_card(earlier)["condition"].endswith("，偏稳")

    plain = recommend_card(say(client, "推荐个理财" + budget, earlier["session_id"]))
    no_history = recommend_card(say(client, "推荐个理财" + budget))
    named = recommend_card(say(client, "推荐个理财，像稳健增利这样的产品" + budget))
    assert plain["items"] == no_history["items"] == named["items"]
    assert any(item["risk_n"] > 2 for item in plain["items"])
    assert plain["condition"] == no_history["condition"] == named["condition"]
    assert "偏稳" not in plain["condition"]


def test_recommend_purpose_only_adds_explanation(client):
    set_profile(4)
    plain = recommend_card(say(client, "有一笔钱半年内要用，推荐个理财，拟投20000元，保留0元"))
    purpose = recommend_card(say(client, "有一笔钱半年内要用，用于应急，推荐个理财，拟投20000元，保留0元"))
    assert purpose["condition"] == plain["condition"] + "，用于应急"
    assert purpose["filtered"] == plain["filtered"]
    assert purpose["weights"] == plain["weights"]
    assert plain["items"] and purpose["items"] == [
        {**item, "reasons": [*item["reasons"], "你提到这笔钱用于应急"]} for item in plain["items"]
    ]


def test_recommend_model_tool_gets_preference_from_latest_user_text(llm_client, fake):
    set_profile(4)
    llm = fake(tool("wealth_recommend", horizon_text="半年内要用"), text("可以参考卡片上的理财产品。"))
    response = say(llm_client, "有一笔钱半年内要用，想稳妥一些，推荐个理财，拟投20000元，保留0元")
    card = recommend_card(response)
    assert response["reply"]["source"] == "llm"
    assert card["condition"].endswith("，偏稳")
    payload = next(json.loads(message["content"]) for message in llm.calls[-1]["messages"]
                   if message["role"] == "tool")
    assert payload["filtered"] == card["filtered"]
    assert payload["filtered_total"] == card["filtered_total"] > len(card["filtered"])
    assert f"另有 {card['filtered_total']} 款不符合条件" in card["reply"]
    assert payload["preference"] == "偏稳，推荐风险上限 R2"


def test_product_list_fit_catalog_and_read_only(client):
    path = "/api/wealth/products"
    before = pending_count()
    expired = client.get(path)
    assert expired.status_code == 200
    assert expired.json()["profile"]["valid"] is False
    unavailable = {"ok": None, "text": "完成风险测评后可知"}
    assert all(item["fit"] == unavailable for item in expired.json()["items"])

    with new_session() as db:
        db.execute(delete(RiskProfile))
        product = db.get(WealthProduct, "WM03")
        product.status = "closed"
        product.aliases = []
        db.commit()
    no_profile = client.get(path)
    assert no_profile.status_code == 200
    assert no_profile.json()["profile"] is None
    assert all(item["fit"] == unavailable for item in no_profile.json()["items"])

    set_profile(3)
    response = client.get(path)
    assert response.status_code == 200
    data = response.json()
    assert data["profile"]["level"] == "C3 平衡型"
    assert data["profile"]["level_num"] == 3 and data["profile"]["valid"] is True
    assert data["profile"]["expires_on"]
    items = {item["code"]: item for item in data["items"]}
    assert list(items) == [p.code for p in PRODUCTS]
    fields = {"code", "name", "short", "aliases", "kind", "risk_level", "risk", "term_days", "term",
              "min_purchase_fen", "min_purchase", "yield_label", "yield", "on_sale", "fit"}
    assert all(set(item) == fields for item in items.values())
    assert items["WM07"]["fit"] == {"ok": False, "text": "超出你的风险承受能力，不能购买"}
    assert items["WM02"]["fit"] == {"ok": True, "text": "在你的承受范围内"}
    assert items["WM02"]["short"] == items["WM02"]["aliases"][0] == "稳盈30天"
    assert items["WM02"]["on_sale"] is True
    assert items["WM03"]["on_sale"] is False and items["WM03"]["short"] == "年年盈365天"
    assert compliant(data)

    assert client.get(path, headers={"X-Entry-Token": ""}).status_code == 401
    detail = client.get(f"{path}/WM02")
    assert detail.status_code == 200
    assert detail.json()["code"] == "WM02" and detail.json()["series"]
    assert pending_count() == before


# ---------- 对比卡与对比数据接口 ----------

def neutral(*items):
    return compliant(*items) and all(
        word not in s for item in items for s in strings(item) for word in ("保本", "稳赚", "最好", "首选")
    )


def test_four_product_card_matches_api_and_rebases_trend(client):
    result = say(client, "活钱宝、稳盈30天、稳健增利、均衡配置混合对比一下")
    card = only(result)
    assert card["type"] == "wealth_compare"
    assert card["codes"] == ["WM01", "WM02", "WM05", "WM06"]
    assert card["short"] == ["活钱宝", "稳盈30天", "稳健增利", "均衡配置混合"]
    assert card["products"] == ["言行活钱宝（虚构）", "稳盈30天（虚构）", "稳健增利（虚构）", "均衡配置混合（虚构）"]
    full = client.get(URL, params={"codes": ",".join(card["codes"])}).json()
    for key in ("rows", "conclusion", "audience", "profile", "disclaimer", "source", "as_of"):
        assert card[key] == full[key]
    assert len(card["audience"]) == 4
    assert card["rows"][-1] == {"label": "适合人群", "values": card["audience"]}
    assert card["rows"][-2] == {"label": "是否适合你", "values": ["完成风险测评后可知"] * 4}
    assert neutral(card, result["reply"])
    trend = card["trend"]
    assert trend["days"] == full["series"]["days"][-92:]
    today = now().date()
    with new_session() as db:
        for code in card["codes"]:
            p = db.get(WealthProduct, code)
            values = [wealth.nav(p, today - timedelta(days=i)) for i in range(91, -1, -1)]
            assert trend["cum_bp"][code] == [float(round((v / values[0] - 1) * 10_000, 2)) for v in values]


def test_five_products_keep_first_four_mentions(client):
    result = say(client, "均衡配置混合、稳健增利、稳盈30天、活钱宝、科技成长对比一下")
    card = only(result)
    assert card["codes"] == ["WM06", "WM05", "WM02", "WM01"]
    assert "提到了 5 款，只对比了前 4 款" in card["reply"]
    assert card["reply"] == result["reply"]["text"]
    assert neutral(card, result["reply"])


def test_compare_asks_for_distinct_products(client):
    # 别名和代码指向同一款，仍要追问另一款。
    result = say(client, "帮我对比一下活钱宝和 WM01")
    assert not result["cards"]
    assert "要对比哪两款产品" in result["reply"]["text"]


def test_compare_api_series_periods_and_suitability(client):
    before = pending_count()
    codes = ["WM01", "WM05", "WM06"]
    response = client.get(URL, params={"codes": ",".join(codes)})
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"codes", "products", "rows", "audience", "conclusion", "profile", "series", "periods",
                         "return_1y_bp", "drawdown_1y_bp", "as_of", "source", "disclaimer"}
    assert data["codes"] == codes == [v["code"] for v in data["products"]]
    assert data["profile"]["valid"] is False
    assert neutral(data)
    days = [now().date() - timedelta(days=i) for i in range(365, -1, -1)]
    series = data["series"]
    assert series["days"] == [d.isoformat() for d in days]
    assert series["days"][-1] == "2026-10-30"
    assert [(p["label"], p["days"]) for p in data["periods"]] == [
        ("近1月", 30), ("近3月", 91), ("近6月", 182), ("近1年", 365)
    ]
    assert data["return_1y_bp"] == data["periods"][-1]["bp"]
    with new_session() as db:
        for view in data["products"]:
            code = view["code"]
            p = db.get(WealthProduct, code)
            assert set(view) == {"code", "name", "short", "kind", "risk_level", "risk", "yield_label", "yield",
                                 "yield_bp", "term", "liquidity", "min_purchase", "fit"}
            label, text, bp = wealth.yield_ref(p)
            assert (view["yield_label"], view["yield"], view["yield_bp"]) == (label, text, round(bp))
            assert view["fit"] == {"ok": None, "text": "完成风险测评后可知"}
            values = [wealth.nav(p, day) for day in days]
            assert series["nav"][code] == [float(round(v, 4)) for v in values]
            assert series["cum_bp"][code] == [float(round((v / values[0] - 1) * 10_000, 2)) for v in values]
            assert series["cum_bp"][code][0] == 0
            assert data["drawdown_1y_bp"][code] == round(wealth._drawdown_bp(p))
            for period in data["periods"]:
                assert type(period["bp"][code]) is int
                assert period["bp"][code] == round((values[-1] / values[-1 - period["days"]] - 1) * 10_000)
            if code == "WM01":
                assert series["yield7d_bp"][code] == [
                    round((v / wealth.nav(p, d - timedelta(days=7)) - 1) * 365 / 7 * 10_000)
                    for d, v in zip(days, values)
                ]
                assert all(type(bp) is int for bp in series["yield7d_bp"][code])
                assert series["per10k"][code] == [
                    float(round((v / wealth.nav(p, d - timedelta(days=1)) - 1) * 10_000, 4))
                    for d, v in zip(days, values)
                ]
            else:
                assert series["yield7d_bp"][code] is None and series["per10k"][code] is None

    set_profile(3)
    data = client.get(URL, params={"codes": " wm06 , wm01 "}).json()
    assert data["codes"] == ["WM06", "WM01"] == [v["code"] for v in data["products"]]
    assert data["profile"]["valid"] is True and data["profile"]["level_num"] == 3
    assert [v["fit"] for v in data["products"]] == [
        {"ok": False, "text": "超出你的风险承受能力，不能购买"}, {"ok": True, "text": "在你的承受范围内"}
    ]
    assert pending_count() == before


@pytest.mark.parametrize("codes", [None, "WM01", "WM01,WM02,WM03,WM04,WM05", "WM01, wm01", "WM01,UNKNOWN", "WM01,,WM05"])
def test_compare_api_rejects_whole_invalid_request(client, codes):
    before = pending_count()
    response = client.get(URL, params={"codes": codes} if codes is not None else {})
    assert response.status_code == 400
    assert set(response.json()) == {"detail"}
    assert re.search(r"[\u4e00-\u9fff]", response.json()["detail"])
    assert pending_count() == before


def test_compare_api_requires_entry(client):
    before = pending_count()
    del client.headers["X-Entry-Token"]
    response = client.get(URL, params={"codes": "WM01,WM05"})
    assert response.status_code == 401
    assert set(response.json()) == {"detail"}
    assert pending_count() == before


def test_compare_and_health_complete_concurrently(client, monkeypatch):
    authenticated, health_in_calendar = Event(), Event()
    check_entry, catch_up = entry.check, main.catch_up

    def check_then_wait(*args, **kwargs):
        result = check_entry(*args, **kwargs)
        authenticated.set()  # 对比请求已经读取核身批次，此时持有事务。
        assert health_in_calendar.wait(3)
        return result

    def calendar(db):
        if authenticated.is_set():
            health_in_calendar.set()
        return catch_up(db)

    monkeypatch.setattr(entry, "check", check_then_wait)
    monkeypatch.setattr(main, "catch_up", calendar)
    started = monotonic()
    codes = ["WM01", "WM02", "WM05", "WM06"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        comparing = pool.submit(client.get, URL, params={"codes": ",".join(codes)})
        assert authenticated.wait(3)
        health = client.get("/api/health")
        response = comparing.result(timeout=3)
    assert monotonic() - started < 3
    assert health.status_code == response.status_code == 200
    assert health.json()["ok"] and response.json()["codes"] == codes


def test_compare_evaluates_each_product_day_once(client, monkeypatch):
    calls = Counter()
    original_nav = wealth.nav

    def counted_nav(product, day=None):
        calls[product.code, day or now().date()] += 1
        return original_nav(product, day)

    monkeypatch.setattr(wealth, "nav", counted_nav)
    card = only(say(client, "活钱宝、稳盈30天、稳健增利、均衡配置混合对比一下"))
    assert max(calls.values()) == 1
    assert Counter(code for code, day in calls) == {code: 373 if code == "WM01" else 366 for code in card["codes"]}


def test_audience_scrubbed_in_card_and_api(client, monkeypatch):
    monkeypatch.setattr(wealth.wm, "audience", lambda kind, term_days: "保本")
    card = only(say(client, "活钱宝和稳盈30天对比一下"))
    full = client.get(URL, params={"codes": "WM01,WM02"}).json()
    for result in (card, full):
        assert result["audience"] == [wealth.HIDDEN] * 2
        assert result["rows"][-1]["values"] == result["audience"]
        assert neutral(result)


# ---------- 规格原句走模型路径（规则路径不认这两句，交给模型） ----------

def test_spec_sentence_steady_six_months_via_model(llm_client, fake):
    set_profile(4)
    fake(tool("wealth_recommend", horizon_text="半年内要用"), text("可以参考卡片上的理财产品。"))
    response = say(llm_client, "有一笔钱半年内要用，推荐个稳一点的，拟投20000元，保留0元")
    card = recommend_card(response)
    assert response["reply"]["source"] == "llm"
    assert card["condition"].endswith("，偏稳")
    assert card["items"] and all(item["risk_n"] <= 2 for item in card["items"])


def test_compare_without_products_asks_via_model(llm_client, fake):
    fake(tool("wealth_compare", products_text="理财产品"), text("要对比哪两款产品？"))
    r = say(llm_client, "帮我对比一下")
    assert not any(c["type"] == "wealth_compare" for c in r["cards"])


@pytest.mark.parametrize("phrase", ["帮我对比一下理财产品", "帮我比较活钱宝", "理财产品哪个好", "理财产品有什么区别"])
def test_explicit_wealth_compare_asks_for_products_without_assessment(client, phrase):
    result = say(client, phrase)
    assert result["cards"] == [] and "要对比哪两款产品" in result["reply"]["text"]


@pytest.mark.parametrize("preference", ["不要太保守", "别那么保守", "不想偏稳", "不用太稳妥"])
def test_negated_steady_preference_preserves_assessed_limit(client, preference):
    set_profile(4)
    card = recommend_card(say(client, f"推荐理财，{preference}，拟投20000元，保留0元，365天后用款"))
    assert "偏稳" not in card["condition"]
    assert 2 < max(item["risk_n"] for item in card["items"]) <= 4
    assert all("你希望偏稳" not in item["reason"] for item in card["filtered"])


def test_explicit_empty_comparison_supersedes_unconfirmed_pick(client):
    set_profile(4)
    sid = say(client, "推荐理财，拟投20000元，保留0元，365天后用款")["session_id"]
    old = only(say(client, "第一个和第二个哪个好", sid))["options"][0]["selection"]
    result = say(client, "帮我对比一下理财产品", sid)
    assert result["cards"] == [] and "要对比哪两款产品" in result["reply"]["text"]
    assert "失效" in only(say(client, "", sid, selection=old))["text"]


def test_comparative_adverb_in_recommendation_keeps_recommend_intent(client):
    set_profile(4)
    assert only(say(client, "推荐比较稳妥的理财产品"))["type"] == "wealth_recommend"
    assert only(say(client, "比较稳健增利和活钱宝"))["codes"] == ["WM05", "WM01"]
