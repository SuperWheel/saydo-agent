"""从真实 FastAPI 对话入口走外卖、网购与银行授权。"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app import clock
from app.core_mock import shops

from .conftest import confirm_only, say
from .helpers import balance, ledger_ok
from .test_pots_card import deposit


def _ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def _pick(client, turn, item_ref):
    card, = turn["cards"]
    choice, = [option for option in card["options"] if option["selection"]["ref"] == item_ref]
    picked = say(client, "", turn["session_id"], selection=choice["selection"])
    assert picked["cards"][0]["selected_ref"] == item_ref


def _address_permission(client, recipient, context, *, allow=True):
    address, = _ok(client.get("/api/scene/profile-refs", params={"kind": "address"}))["items"]
    assert address["verified"] and address["masked_label"]
    disclosure = _ok(client.post("/api/scene/disclosures", json={
        "recipient": recipient, "purpose": "delivery", "fields": ["address"],
        "subject_ref": address["ref"], "context_ref": context, "allow": allow,
        "request_id": f"{recipient}-{context}-address-{allow}",
    }))
    assert disclosure["status"] == ("allowed" if allow else "withheld")
    assert ("grant_ref" in disclosure) == allow
    return {"address_ref": address["ref"], "grant_ref": disclosure.get("grant_ref", "withheld")}


def _propose(client, turn, quote, request_id, **source):
    fields = {"grant_ref": quote["grant_ref"]} if "grant_ref" in quote else {}
    return client.post("/api/scene/proposals", json={
        "operation": quote["operation"], "ref": quote["quote_ref"], "ref_version": quote["version"],
        "session_id": turn["session_id"], "request_id": request_id, **fields, **source,
    })


def _confirm(client, proposal):
    card = proposal["card"]
    assert card["type"] == "confirm" and card["level"] == "YELLOW"
    assert (card["action_id"], card["digest"]) == (proposal["action_id"], proposal["digest"])
    confirmed = _ok(confirm_only(client, card))
    assert confirmed["status"] == "awaiting_auth"
    auth = confirmed["card"]
    assert (auth["action_id"], auth["digest"]) == (card["action_id"], card["digest"])
    return auth


def _verify(client, auth):
    return client.post(f"/api/auth/challenges/{auth['challenge_id']}/verify", json={
        "factor": "face", "value": f"face-ok:{auth['digest']}",
    })


def _set_module(client, module, connected):
    items = _ok(client.get("/api/mcp/connections"))["items"]
    row, = [item for item in items if item["module"] == module]
    result = _ok(client.put(f"/api/mcp/connections/{module}", json={
        "connected": connected, "expected_version": row["version"],
    }))
    assert result["item"]["connected"] is connected


def _order_url(receipt):
    assert receipt["status"] == "succeeded", receipt
    assert receipt["card"]["order_id"] == dict(receipt["card"]["rows"])["订单号"]
    return "/api/scene/orders/" + receipt["card"]["order_id"]


def _assert_purchase_cards(receipt, proposal, domain):
    order_id = receipt["card"]["order_id"]
    assert receipt["extra_cards"] == [{"type": "life_order", "order_id": order_id, "domain": domain}]
    for label in ("餐品" if domain == "food" else "商品", "规格", "数量", "最晚送达"):
        values = [value for key, value in receipt["card"]["rows"] if key == label]
        assert values == [dict(proposal["card"]["rows"])[label]]


@pytest.mark.parametrize(("request_text", "scene"), [
    ("想买双步行鞋", "shop"), ("查家庭水电费", "utility"), ("三天后去杭州出差，14:00到会场，预算380元", "travel"),
])
def test_lunch_clarification_yields_to_new_scene(client, request_text, scene):
    lunch = say(client, "想点午餐")
    assert "预算" in lunch["reply"]["text"]
    card, = say(client, request_text, lunch["session_id"])["cards"]
    assert card["scene"] == scene and card["options"]


def test_order_query_without_purchase_clears_lunch_clarification(client):
    sid = say(client, "想点午餐")["session_id"]
    reply = say(client, "刚才的外卖订单", sid)
    assert reply["cards"] == [] and reply["reply"]["text"] == "没有找到最近的外卖或网购订单"
    assert say(client, "40元", sid)["cards"] == []


def test_lunch_chat_selection_and_paid_order_survive_food_disconnect(client):
    """A06–A07：手填最晚时间，点选准时餐，支付后断联再查原单。"""
    before = balance(client)
    _set_module(client, "calendar", False)
    first = say(client, "帮我点午餐外卖，预算40元，想提前10分钟收到")
    gap, = first["cards"]
    assert (gap["type"], gap["module"], gap["scene"], gap["manual"]["input"]) == ("mcp_gap", "calendar", "food", "time")
    turn = say(client, "", first["session_id"], selection={"type": "manual_time", "module": "calendar", "value": "12:30"})
    card, = turn["cards"]
    menu = card["scene_data"]
    assert menu["deadline_source"] == "manual" and menu["deliver_before"][11:16] == "12:30"
    assert turn["session_id"] == first["session_id"]
    assert {option["selection"]["ref"] for option in card["options"]} == {"F11", "F12"}
    assert [(item["total_fen"], item["eta_window"]["end_at"][11:16]) for item in menu["eligible"]] == [
        (3600, "12:26"), (3200, "12:29"),
    ]
    late, = menu["excluded"]
    assert (late["total_fen"], late["eta_window"]["end_at"][11:16]) == (3200, "12:35")
    assert late["reasons"][0]["code"] == "DELIVERY_TOO_LATE"
    assert balance(client) == before
    _pick(client, turn, "F11")

    body = {"item_ref": "F11", "spec": "less_rice", "quantity": 1,
            "deliver_before": menu["deliver_before"], "budget_fen": menu["budget_fen"]}
    withheld = _address_permission(client, "food", "F11", allow=False)
    blocked = client.post("/api/scene/food/quotes", json=body | withheld)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"
    address = _address_permission(client, "food", "F11")
    quote = _ok(client.post("/api/scene/food/quotes", json=body | address))
    proposal = _ok(_propose(client, turn, quote, "lunch-pay", source_ref="debit"))
    rows = dict(proposal["card"]["rows"])
    assert rows["规格"] == "少饭" and rows["最晚送达"] == "10-30 12:26"
    assert proposal["card"]["amount"] == "36.00"
    auth = _confirm(client, proposal)
    assert balance(client) == before
    receipt = _ok(_verify(client, auth))
    url = _order_url(receipt)
    assert receipt["card"]["status_label"] == "付款成功"
    assert dict(receipt["card"]["rows"])["机构状态"] == "已接单"
    _assert_purchase_cards(receipt, proposal, "food")
    assert say(client, "查一下午饭订单", turn["session_id"])["cards"] == receipt["extra_cards"]
    duplicate = _propose(client, turn, quote, "lunch-again", source_ref="debit")
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "ALREADY_SUBMITTED"
    assert duplicate.json()["detail"]["ref"] == receipt["card"]["order_id"]
    estimate = _ok(client.post(f"{url}/cancel-quote", json={}))
    assert estimate["original_source_label"] == dict(proposal["card"]["rows"])["资金来源"]
    assert _ok(_verify(client, auth)) == receipt
    paid = _ok(client.get(url))
    assert (paid["bank_state"], paid["provider_state"], paid["amount_fen"]) == ("paid", "accepted", 3600)
    assert (paid["item"]["spec"], paid["item"]["quantity"]) == ("less_rice", 1)

    _set_module(client, "food", False)
    assert say(client, "刚才的外卖订单")["cards"] == receipt["extra_cards"]
    clock.travel(timedelta(minutes=17))
    disconnected = _ok(client.get(url))
    assert disconnected["stale"] is True and disconnected["bank_state"] == "paid"
    assert disconnected["provider_state"] == "accepted"
    _set_module(client, "food", True)
    recovered = _ok(client.get(url))
    assert recovered["stale"] is False and recovered["provider_state"] == "delivering"
    assert recovered["receipt_ref"] == paid["receipt_ref"]
    assert Decimal(before.replace(",", "")) - Decimal(balance(client).replace(",", "")) == 36
    assert ledger_ok(client)


def test_shop_chat_switch_expired_selection_then_return_to_original_pot(client, monkeypatch):
    """A08–A09：仅关联网购，换款并拒绝旧报价，签收后按原单退还心愿罐。"""
    pot_id = deposit(client, amount_fen=50_000, purpose="网购步行鞋")
    pot_source = f"pot:{pot_id}"
    before = balance(client)
    for row in _ok(client.get("/api/mcp/connections"))["items"]:
        if row["module"] != "shop":
            _set_module(client, row["module"], False)

    turn = say(client, "帮我网购步行鞋，预算350元")
    card, = turn["cards"]
    assert card["scene"] == "shop"
    data = card["scene_data"]
    assert (data["category"], data["preference"], data["max_fen"]) == ("shoes", "日常步行", 35000)
    assert [(item["sku"], item["price_fen"]) for item in card["scene_data"]["items"]] == [
        ("S303", 26900), ("S301", 32900),
    ]
    _pick(client, turn, "S303")
    address = _address_permission(client, "shop", "S303")
    first = _ok(client.post("/api/scene/shop/quotes", json={
        "sku": "S303", "size": "39", "quantity": 1, **address,
    }))
    old = _ok(_propose(client, turn, first, "shoe-first", source_ref="debit"))
    assert old["card"]["amount"] == "269.00"

    _pick(client, turn, "S301")
    address = _address_permission(client, "shop", "S301")
    body = {"sku": "S301", "size": "41", "quantity": 1, **address}
    # 只缩短这次报价的有效期，让它先于独立的地址许可及银行核身过期。
    with monkeypatch.context() as short_quote:
        short_quote.setattr(shops, "QUOTE_TTL", timedelta(minutes=1))
        selected = _ok(client.post("/api/scene/shop/quotes", json=body))
    expires = datetime.fromisoformat(selected["expires_at"]).replace(tzinfo=None)
    clock.travel(expires - clock.now() - timedelta(seconds=1))
    proposal = _ok(_propose(client, turn, selected, "shoe-selected", source_ref="pot", pot_id=pot_id))
    assert dict(proposal["card"]["rows"])["规格"] == "S301 · 41"
    assert proposal["card"]["amount"] == "329.00" and proposal["digest"] != old["digest"]
    assert proposal["card"]["void_action_ids"] == [old["action_id"]]
    assert "已作废" in proposal["card"]["void_reason"]
    reused = _ok(_propose(client, turn, selected, "shoe-selected-again", source_ref="pot", pot_id=pot_id))
    assert reused["card"] == proposal["card"]
    rejected = confirm_only(client, old["card"])
    assert rejected.status_code == 409 and rejected.json()["detail"] == "这张确认卡已作废，没有扣款，请按新的确认卡办理。"
    auth = _confirm(client, proposal)
    clock.travel(timedelta(seconds=2))
    assert _ok(_verify(client, auth))["status"] == "invalidated"
    assert _ok(client.get("/api/scene/orders", params={"domain": "shop"}))["items"] == []
    pot_url = f"/api/pots/{pot_id}/txns"
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 50000

    refreshed = _ok(client.post("/api/scene/shop/quotes", json=body))
    retry = _ok(_propose(client, turn, refreshed, "shoe-requote", source_ref="pot", pot_id=pot_id))
    receipt = _ok(_verify(client, _confirm(client, retry)))
    _assert_purchase_cards(receipt, retry, "shop")
    url = _order_url(receipt)
    order = _ok(client.get(url))
    assert (order["item"]["sku"], order["item"]["size"], order["amount_fen"], order["source_ref"]) == (
        "S301", "41", 32900, pot_source,
    )
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 17100
    assert balance(client) == before
    delivery = datetime.fromisoformat(order["item"]["delivery_window"]["end_at"]).replace(tzinfo=None)
    clock.travel(delivery - clock.now())
    assert _ok(client.get(url))["provider_state"] == "delivered"
    before_return = balance(client)
    aftersale = _ok(client.post(f"{url}/cancel-quote", json={"reason": "尺码不合"}))
    assert aftersale["original_source_label"] == "心愿罐 · 网购步行鞋"
    assert aftersale["cancellable"] and aftersale["original_source"] == pot_source
    assert (aftersale["refund_fen"], aftersale["fee_fen"]) == (32900, 0)
    action = _ok(_propose(client, turn, aftersale, "shoe-return"))
    refund_receipt = _ok(_verify(client, _confirm(client, action)))
    assert dict(refund_receipt["card"]["rows"])["银行状态"] == "退款处理中"
    refund_url = _order_url(refund_receipt)
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 17100
    refunded = _ok(client.get(refund_url))
    assert (refunded["bank_state"], refunded["provider_state"], refunded["refund_fen"]) == ("refunded", "returned", 32900)
    assert refunded["parent_order_id"] == order["order_id"]
    assert _ok(client.get(url))["bank_state"] == "refunded"
    assert say(client, "查看原单", turn["session_id"])["cards"] == receipt["extra_cards"]
    assert _ok(client.get(refund_url))["receipt_ref"] == refunded["receipt_ref"]
    pot = _ok(client.get(pot_url))
    assert pot["pot"]["balance_fen"] == 50000
    assert [(row["kind"], row["amount_fen"]) for row in pot["items"]] == [
        ("refund", 32900), ("pay", -32900), ("deposit", 50000),
    ]
    assert balance(client) == before_return and ledger_ok(client)

def test_lunch_deadline_from_calendar_or_explicit_time(client):
    data = say(client, "午餐预算40元，提前10分钟收餐")["cards"][0]["scene_data"]
    assert (data["deadline_source"], data["deliver_before"][11:16]) == ("calendar", "12:30")
    data = say(client, "午餐预算40元，12:25送到")["cards"][0]["scene_data"]
    assert (data["deadline_source"], data["deliver_before"][11:16]) == ("manual", "12:25")


def test_req07_quick_suggestions_use_real_scene_routes(client):
    food, = say(client, "中午 12:40 开会，帮我点份 40 元内的午饭")["cards"]
    assert food["scene"] == "food" and food["options"]
    assert (food["scene_data"]["budget_fen"], food["scene_data"]["deliver_before"][11:16]) == (4000, "12:40")
    shop, = say(client, "帮我买双 350 元内的步行鞋")["cards"]
    assert shop["scene"] == "shop" and shop["scene_data"]["max_fen"] == 35000
    assert {i["sku"] for i in shop["scene_data"]["items"]} == {"S301", "S303"}
    utility, = say(client, "查一下家里的水电费")["cards"]
    assert utility["scene"] == "utility" and utility["options"]
    turn = say(client, "下周三去杭州出差，帮我比较高铁和飞机")
    sid = turn["session_id"]
    card, = turn["cards"]
    assert [s["field"] for s in card["missing"]] == ["arrive_by", "budget"]
    assert all(s["label"] and s["presets"] for s in card["missing"])
    data = say(client, "14点前到，380", sid)["cards"][0]["scene_data"]
    assert data["constraints"] == {"from_place": "上海", "destination": "杭州", "date": "2026-11-04",
                                   "arrive_by": "14:00", "budget_fen": 38000, "event_ref": None}
    assert {i["mode"] for i in data["options"]} == {"rail", "air"}
    same = say(client, "下周三去上海出差，帮我比较高铁和飞机")
    card, = same["cards"]
    assert "不同城市" in card["question"] and "北京、上海" in card["question"]
    assert [s["field"] for s in card["missing"]][0] == "destination"


@pytest.mark.parametrize("reply", ["14点前到，380", "380，下午2点前到"])
def test_travel_only_asks_missing_fields_and_accepts_combined_reply(client, reply):
    turn = say(client, "下周三去杭州出差，帮我比较高铁和飞机")
    card, = turn["cards"]
    assert card["scene_data"] == {} and card["options"] == []
    assert [s["field"] for s in card["missing"]] == ["arrive_by", "budget"]
    data = say(client, reply, turn["session_id"])["cards"][0]["scene_data"]
    assert data["constraints"]["date"] == "2026-11-04" and data["constraints"]["budget_fen"] == 38000
    assert data["constraints"]["arrive_by"] == "14:00" and data["trip_id"]
    other = say(client, "下周五从南京去杭州出差，14:00到会场，预算380元")["cards"][0]["scene_data"]
    assert (other["constraints"]["from_place"], other["constraints"]["destination"]) == ("南京", "杭州")
    assert {i["mode"] for i in other["options"]} == {"rail", "air"}


def test_travel_presets_can_fill_one_field_per_turn(client):
    turn = say(client, "帮我安排出差")
    sid = turn["session_id"]
    for name in ("destination", "date", "arrive_by", "budget"):
        card, = turn["cards"]
        slot = card["missing"][0]
        assert slot["field"] == name and card["scene_data"] == {}
        turn = say(client, slot["presets"][0], sid)
    data = turn["cards"][0]["scene_data"]
    assert data["trip_id"] and data["constraints"]["date"] == "2026-11-04"


def test_travel_continues_existing_text_only_clarification(client):
    from app.db import new_session
    from app.models import ChatSession

    sid = say(client, "你好")["session_id"]
    with new_session() as db:
        session = db.get(ChatSession, sid)
        session.state = {"scene_domain": "travel", "scene_clarify": {
            "domain": "travel", "text": "下周三去杭州出差", "manual_value": None}}
        db.commit()
    data = say(client, "14点前到，380", sid)["cards"][0]["scene_data"]
    assert data["constraints"]["destination"] == "杭州" and data["constraints"]["budget_fen"] == 38000


def test_food_and_shop_missing_presets_round_trip(client):
    lunch = say(client, "帮我点午餐，12:40送到")
    food, = lunch["cards"]
    budget, = food["missing"]
    assert budget["field"] == "budget" and budget["label"] == "午餐预算"
    data = say(client, budget["presets"][0], lunch["session_id"])["cards"][0]["scene_data"]
    assert data["budget_fen"] == 4000 and data["deliver_before"][11:16] == "12:40"
    start = say(client, "想网购，预算350元")
    category, = start["cards"][0]["missing"]
    assert category["field"] == "category" and category["label"]
    shop = say(client, "耳机", start["session_id"])["cards"][0]["scene_data"]
    assert shop["category"] == "digital" and shop["max_fen"] == 35000


def test_manual_deadline_survives_missing_lunch_budget(client):
    _set_module(client, "calendar", False)
    turn = say(client, "帮我点午餐外卖")
    sid = turn["session_id"]
    answer = say(client, "", sid, selection={"type": "manual_time", "module": "calendar", "value": "12:29"})
    assert "预算" in answer["reply"]["text"]
    data = say(client, "午餐预算40元", sid)["cards"][0]["scene_data"]
    assert data["deadline_source"] == "manual" and data["deliver_before"][11:16] == "12:29"


def test_trip_manual_date_and_followup_keep_original_trip(client):
    _set_module(client, "calendar", False)
    turn = say(client, "去杭州出差，14:00到会场，预算380元")
    sid = turn["session_id"]
    gap, = turn["cards"]
    assert (gap["type"], gap["required"], gap["module"], gap["manual"]["input"]) == ("mcp_gap", False, "calendar", "date")
    assert gap["missing"][0]["field"] == "date" and gap["missing"][0]["presets"][0] == "2026-10-31"
    select_date = {"type": "manual_time", "module": "calendar", "value": "2026-11-02"}
    assert not say(client, "", sid, selection=select_date | {"value": "2026-02-31"})["cards"]
    first = say(client, "", sid, selection=select_date)["cards"][0]["scene_data"]
    assert first["constraints"]["date"] == "2026-11-02"
    again = say(client, "2026-11-02去杭州出差，14:00到会场，预算380元", sid)["cards"][0]["scene_data"]
    assert (again["trip_id"], again["version"]) == (first["trip_id"], first["version"])
    _ok(client.patch(f"/api/scene/trips/{first['trip_id']}", json={"expected_version": again["version"], "budget_fen": 42000}))
    updated = say(client, "截止改成14:30", sid)["cards"][0]["scene_data"]
    assert updated["trip_id"] == first["trip_id"] and updated["constraints"]["arrive_by"] == "14:30"
    assert updated["constraints"]["budget_fen"] == 42000
    unsupported = say(client, "2026-11-03去拉萨出差，15:00到会场，预算480元", sid)["cards"][0]
    assert [s["field"] for s in unsupported["missing"]] == ["destination"]
    other = say(client, "改成去杭州", sid)["cards"][0]["scene_data"]
    assert other["trip_id"] != first["trip_id"]
