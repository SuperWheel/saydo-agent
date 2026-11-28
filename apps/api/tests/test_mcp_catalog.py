import sqlite3
import ast
from contextlib import closing

import pytest

from app.mcp_catalog import catalog
from app.mcp_catalog.demo import demonstrate
from app.mcp_catalog.spec import InvalidArguments


def test_distributed_database_rebuilds_and_replays_every_example(tmp_path):
    built = catalog.build(tmp_path / "rebuilt.sqlite3")
    for dbfile in (built, catalog.DATABASE):
        assert catalog.verify(dbfile) == {
            "services": dict.fromkeys(catalog.SERVICES, 100), "unique_names": 600, "examples_passed": 600,
            "acceptance_cases": 20, "mapped_tools": 600}
    with closing(sqlite3.connect(built)) as rebuilt, closing(sqlite3.connect(catalog.DATABASE)) as shipped:
        sql = "SELECT * FROM tools ORDER BY name"
        assert rebuilt.execute(sql).fetchall() == shipped.execute(sql).fetchall()


def test_find_tools_and_read_a_schema():
    assert catalog.listing("calendar", limit=2)["total"] == 100
    a = catalog.listing("shop", limit=10)
    b = catalog.listing("shop", offset=10, limit=10)
    assert not ({r["name"] for r in a["items"]} & {r["name"] for r in b["items"]})
    assert any(r["name"] == "calendar.lunch_deadline" for r in catalog.listing(query="lunch_deadline")["items"])
    assert catalog.listing("travel", query="候补")["total"] > 0
    assert catalog.listing(query="%_")["total"] == 0
    detail = catalog.describe("food.price_breakdown")
    assert detail["input_schema"]["properties"]["quantity"]["type"] == "integer"
    assert detail["output_schema"]["properties"]["total_fen"]["description"]
    assert detail["sources"] and detail["permission"] and detail["fallback"]
    with pytest.raises(catalog.UnknownTool):
        catalog.describe("bank.pay")


def test_case_filter_composes_with_service_and_returns_matching_details():
    matched = catalog.listing("travel", case_id="A14", limit=600)
    assert matched["total"] == len(matched["items"]) > 0
    for row in matched["items"]:
        assert row["service"] == "travel"
        assert "A14" in catalog.describe(row["name"])["case_ids"]


def test_interoperable_meal_and_trip_examples():
    demo = demonstrate()
    _, menu, price = demo["午休点餐"]
    assert {r["item_ref"] for r in menu["result"]["eligible"]} == {"F11", "F12"}
    assert [r["item_ref"] for r in menu["result"]["excluded"]] == ["F13"]
    assert price["result"]["total_fen"] in (3200, 3600)
    _, _, transfer, arrival = demo["出差到会场"]
    assert transfer["result"]["transfer_fen"] == 1200
    assert arrival["result"]["door_arrival"][11:16] == "13:25"
    assert demo["网购选款"][-1]["result"]["total_fen"] in (26900, 32900)
    assert demo["水电缴费准备"][-1]["result"]["operation"] == "utility.pay"


def test_price_reacts_to_arguments_and_rejects_bad_inputs():
    args = {"item_ref": "F11", "quantity": 2}
    assert catalog.call("food.price_breakdown", args)["result"] == {
        "base_fen": 6400, "delivery_fen": 400, "total_fen": 6800}
    for invalid in [args | {"quantity": True}, args | {"quantity": 0}, args | {"pay": True}, {}]:
        with pytest.raises(InvalidArguments):
            catalog.call("food.price_breakdown", invalid)


def test_meal_quotes_and_both_standard_fares_match_scene_fixtures():
    from app.scenes import commerce, travel

    for ref, meal in commerce.MEALS.items():
        result = catalog.call("food.price_breakdown", {"item_ref": ref, "quantity": 2})["result"]
        assert result["total_fen"] == 2 * meal.unit_fen + meal.fees_fen
    args = catalog.describe("travel.compare_modes")["example_input"]
    for opt in catalog.call("travel.compare_modes", args)["result"]["options"]:
        number, cabin, fare, _, _, minutes, transfer = travel._SERVICES[opt["mode"]]
        assert (opt["service_no"], opt["class_label"], opt["base_fen"]) == (number, cabin, fare)
        assert (opt["transfer_minutes"], opt["estimated_total_fen"]) == (minutes, fare + transfer)


def test_cited_source_files_and_python_symbols_exist():
    api_root = catalog.DATABASE.parents[2]
    symbols = {}
    for tool in catalog.registry().values():
        for source in tool.sources:
            filename, _, symbol = source.partition(":")
            path = api_root / filename
            assert path.is_file(), (tool.name, source)
            if symbol:
                if path not in symbols:
                    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
                    symbols[path] = {getattr(node, "name", getattr(node, "id", None)) for node in ast.walk(tree)}
                assert symbol in symbols[path], (tool.name, source)
