"""用模拟 MCP 的实际返回驱动比赛后端，由原业务接口按本人状态重新核价。"""
from uuid import uuid4

from .helpers import balance
from .test_scene_commerce_live import _address_permission
from .test_scene_shared import ok


def call_example(client, name, **overrides):
    url = "/api/mcp/catalog/" + name
    example = ok(client.get(url))["example_input"]
    result = ok(client.post(url + "/call", json={"arguments": example | overrides}))
    assert result["simulated"]
    return result["result"]


def test_settings_discovers_six_tool_sets(client):
    for link in ok(client.get("/api/mcp/connections"))["items"]:
        page = ok(client.get(link["catalog_url"] + "&limit=1"))
        assert page["total"] == 100
        assert page["items"][0]["service"] == link["module"]


def test_calendar_lunch_to_actual_food_quote(client):
    before = balance(client)
    cutoff = call_example(client, "calendar.lunch_deadline")["deliver_before"]
    menu = call_example(client, "food.lunch_options", deliver_before=cutoff,
                        as_of=cutoff[:10] + "T12:00:00+08:00", budget_fen=4000)
    selected = next(item for item in menu["eligible"] if item["item_ref"] == "F11")
    grant = _address_permission(client, "food", selected["item_ref"])
    quote = ok(client.post("/api/scene/food/quotes", json={
        **grant, "item_ref": selected["item_ref"], "spec": selected["specs"][0], "quantity": 1,
        "deliver_before": cutoff, "budget_fen": menu["budget_fen"]}))
    assert quote["item_ref"] == selected["item_ref"]
    assert quote["total_fen"] == selected["total_fen"] == 3600
    assert balance(client) == before


def test_walking_shortlist_sku_to_actual_shop_quote(client):
    first = call_example(client, "shop.walking_shortlist")["items"][0]
    live = ok(client.get("/api/scene/shop/items", params={"category": "shoes"}))["items"]
    item = next(row for row in live if row["sku"] == first["sku"])
    size = next(s["size"] for s in item["sizes"] if s["available"])
    grant = _address_permission(client, "shop", item["sku"])
    quote = ok(client.post("/api/scene/shop/quotes", json={
        **grant, "sku": first["sku"], "size": size, "quantity": 1}))
    assert quote["sku"] == first["sku"] and quote["base_fen"] == item["price_fen"]


def test_catalog_bill_version_matches_provider_before_payment(client):
    ok(client.post("/dev/fast-forward", json={"days": 7}))
    bill, = call_example(client, "utility.period_bills", household_ref="HH-E", period="2026-11",
                         as_of="2026-11-06T12:00:00+08:00")["bills"]
    url = "/api/scene/utility/accounts/" + bill["household_ref"] + "/bills"
    current, = ok(client.get(url, params={"period": bill["period"]}))["bills"]
    assert (bill["bill_ref"], bill["version"], bill["due_fen"]) == (
        current["bill_ref"], current["version"], current["due_fen"]) == ("E11", 1, 8500)


def test_trip_brief_to_live_trip_and_map_comparison(client):
    brief = call_example(client, "calendar.trip_brief")
    fields = {k: brief[k] for k in ("date", "destination", "arrive_by")}
    trip = ok(client.post("/api/scene/trips", json={
        **fields, "budget_fen": 38000, "from_place": "上海", "request_id": uuid4().hex}))
    simulated = call_example(client, "travel.compare_modes", date=brief["date"],
                             arrive_by=brief["arrive_by"], budget_fen=38000)
    live = ok(client.get("/api/scene/trips/" + trip["trip_id"] + "/options"))["options"]
    for offer in simulated["options"]:
        actual = next(row for row in live if row["mode"] == offer["mode"] and row["variant"] == "standard")
        leg = call_example(client, "map.venue_estimate", mode=offer["mode"],
                           destination=brief["destination"], arrive_at=offer["arrive_at"])
        assert actual["base_fen"] == offer["base_fen"]
        assert actual["transfer_minutes"] == leg["transfer_minutes"]
        assert actual["eligible"] == offer["eligible"]
