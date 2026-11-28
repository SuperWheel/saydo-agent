from collections import Counter
from datetime import datetime, time, timedelta
from itertools import permutations
from types import SimpleNamespace

from app import clock
from app.scenes import travel
from app.travel_schedule import ANCHOR_DATE, CITIES, TEMPLATES, WEEK_DAYS, hub

from .conftest import say
from .test_mcp_catalog_api import bank_snapshot
from .test_scene_catalog_handoffs import call_example
from .test_scene_shared import ok
from .test_scene_travel import _bank_grant, _proposal_card, quote


def test_every_city_pair_has_both_modes_on_every_template_day():
    start = datetime.combine(ANCHOR_DATE, time(5))
    clock.set_time(start)
    pairs = set(permutations(CITIES, 2))
    assert len(pairs) == 90 and len(TEMPLATES) == WEEK_DAYS == 7
    for index, template in enumerate(TEMPLATES):
        day = start.date() + timedelta(days=index)
        assert template.keys() == pairs
        for origin, destination in pairs:
            trip = SimpleNamespace(id="coverage", created_at=start, constraints={
                "date": day.isoformat(), "from_place": origin, "destination": destination,
                "arrive_by": "23:30", "budget_fen": 250000,
            })
            offers = list(travel._offers(trip, mapped=True))
            generated = template[origin, destination]
            counts = Counter(service.mode for service in generated)
            assert all(2 <= counts[mode] <= 4 for mode in ("rail", "air"))
            assert len({row["offer_ref"] for row in offers}) == len(offers)
            by_number = {row["service_no"]: row for row in offers}
            for service in generated:
                row = by_number[service.service_no]
                station, minutes, fare = hub(service.mode, destination)
                assert row["station_refs"] == [hub(service.mode, origin)[0], station]
                assert row["depart_at"] < row["arrive_at"] < row["door_arrival"]
                assert row["depart_at"][:10] == row["arrive_at"][:10] == day.isoformat()
                assert row["transfer_minutes"] == minutes and row["transfer_fen"] == fare
                assert row["estimated_total_fen"] == service.base_fen + fare
                assert row["sale_state"] == "available" and row["class_label"] and row["eligible"]
            if (origin, destination) == ("上海", "杭州"):
                assert by_number["G7301"]["base_fen"] == 33800
                assert by_number["MU5101"]["base_fen"] == 32000


def test_today_options_follow_demo_time_travel_and_wrap_after_seven_days(client):
    clock.set_time(datetime.combine(ANCHOR_DATE, time(5)))

    def today():
        card, = say(client, "今天从北京到广州比较高铁和飞机，23:30到会场，预算2500元")["cards"]
        data = card["scene_data"]
        assert data["constraints"]["date"] == clock.now().date().isoformat()
        return data

    def schedule(rows):
        return sorted((row["service_no"], row["depart_at"][11:], row["arrive_at"][11:], row["base_fen"])
                      for row in rows)

    first = today()
    assert {row["service_no"] for row in first["options"]} == {
        service.service_no for service in TEMPLATES[0]["北京", "广州"]}
    ok(client.post("/dev/time-travel", json={"days": 1}))
    next_day = today()
    assert {row["service_no"] for row in next_day["options"]} == {
        service.service_no for service in TEMPLATES[1]["北京", "广州"]}
    assert schedule(next_day["options"]) != schedule(first["options"])
    ok(client.post("/dev/time-travel", json={"days": 6}))
    assert schedule(today()["options"]) == schedule(first["options"])
    original = ok(client.get(f"/api/scene/trips/{first['trip_id']}/options"))["options"]
    assert {row["offer_ref"] for row in original} == {row["offer_ref"] for row in first["options"]}


def test_chat_beijing_to_guangzhou_select_quote_and_confirmation_card(client):
    result = say(client, "明天北京市到广州出差，23:30到会场，预算2500元")
    card, = result["cards"]
    data = card["scene_data"]
    assert card["scene"] == "travel" and data["constraints"]["destination"] == "广州"
    assert {row["mode"] for row in data["options"]} == {"rail", "air"}
    offer = next(row for row in data["options"] if row["mode"] == "rail" and row["eligible"])
    assert offer["station_refs"] == ["北京西站", "广州南站"]
    pick = next(choice["selection"] for choice in card["options"] if choice["selection"]["ref"] == offer["offer_ref"])
    selected, = say(client, "", result["session_id"], selection=pick)["cards"]
    assert selected["selected_ref"] == offer["offer_ref"]

    path = f"/api/scene/trips/{data['trip_id']}"
    quoted = ok(quote(client, path, offer, **_bank_grant(client, path)))
    assert quoted["service_no"] == offer["service_no"] and quoted["total_fen"] == offer["base_fen"]
    confirmation = _proposal_card(client, result["session_id"], quoted)
    assert confirmation["action_id"] and confirmation["digest"]
    assert confirmation["level"] == "RED"


def test_route_aware_mcp_search_comparison_and_map_handoff(client):
    clock.set_time(datetime.combine(clock.now().date(), time(5)))
    before = bank_snapshot()
    route = {"from_place": "北京", "destination": "广州会场"}
    board = ok(client.post("/api/mcp/catalog/travel.search_board/call", json={"arguments": route}))["result"]["options"]
    counts = Counter(row["mode"] for row in board)
    assert counts["rail"] >= 2 and counts["air"] >= 2
    day = clock.now().date().isoformat()
    assert all(row["depart_at"][:10] == day for row in board)
    compared = call_example(client, "travel.compare_modes", **route, date=day, arrive_by="23:30", budget_fen=250000)
    assert {row["offer_ref"] for row in compared["options"]} == {row["offer_ref"] for row in board}
    selected = next(row for row in compared["options"] if row["mode"] == "air")
    detail = call_example(client, "travel.offer_detail", offer_ref=selected["offer_ref"], date=day,
                          as_of=travel._iso(clock.now()))["offer"]
    assert detail in board
    assert call_example(client, "travel.prepare_buy", offer_ref=detail["offer_ref"], date=day)["quote_body"]["intent"] == "buy"
    estimate = call_example(client, "map.venue_estimate", mode="air", destination=route["destination"],
                            arrive_at=selected["arrive_at"])
    assert estimate == {key: selected[key] for key in ("transfer_minutes", "transfer_fen", "door_arrival")}
    assert bank_snapshot() == before


def test_chat_lists_supported_cities_and_keeps_default_origin(client):
    turn = say(client, "明天去苏州出差，23:30到会场，预算2500元")
    clarify, = turn["cards"]
    assert all(city in clarify["question"] for city in CITIES)
    assert [slot["field"] for slot in clarify["missing"]] == ["destination"]
    revised, = say(client, "去成都", turn["session_id"])["cards"]
    constraints = revised["scene_data"]["constraints"]
    assert (constraints["from_place"], constraints["destination"]) == ("上海", "成都")
