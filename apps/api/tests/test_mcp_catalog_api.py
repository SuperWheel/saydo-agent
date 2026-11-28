from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.db import new_session
from app.mcp_catalog import catalog
from app.models import Account, PendingAction, Transaction
from app.scenes.common import Disclosure, Quote, SceneOrder
from .conftest import enter
from .test_account_session import B, browser, sign_in
from .test_scene_shared import connections, ok, switch

ROOT = "/api/mcp/catalog"


def call(client, name, args):
    return client.post(f"{ROOT}/{name}/call", json={"arguments": args})


def bank_snapshot():
    with new_session() as db:
        balances = tuple(db.execute(select(Account.id, Account.balance_fen).order_by(Account.id)))
        counts = tuple(db.scalar(select(func.count()).select_from(model))
                       for model in (Transaction, PendingAction, Quote, Disclosure, SceneOrder))
        return balances, counts


def test_all_public_examples_leave_bank_state_untouched(client):
    snapshot = bank_snapshot()
    tools = ok(client.get(ROOT, params={"limit": 600}))
    assert tools["total"] == len(tools["items"]) == 600
    for item in tools["items"]:
        name = item["name"]
        detail = catalog.describe(name)
        response = call(client, name, detail["example_input"])
        assert response.is_success, (name, response.text)
        observed = response.json()
        assert observed["simulated"] and observed["result"] == detail["example_output"], name
    assert bank_snapshot() == snapshot


def test_discovery_authentication_and_connection_gate(client):
    name = "food.price_breakdown"
    args = {"item_ref": "F11", "quantity": 1}
    token = client.headers.pop("X-Entry-Token")
    try:
        assert client.get(ROOT).status_code in (401, 403)
        assert client.get(f"{ROOT}/{name}").status_code in (401, 403)
        assert call(client, name, args).status_code in (401, 403)
    finally:
        client.headers["X-Entry-Token"] = token
    ok(switch(client, "food", False))
    page = ok(client.get(ROOT, params={"service": "food", "q": name}))
    assert page["total"] == 1 and page["items"][0]["connected"] is False
    assert ok(client.get(f"{ROOT}/{name}"))["connected"] is False
    refused = call(client, name, args)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "MODULE_DISCONNECTED"
    assert connections(client)["connected_count"] == 5
    ok(switch(client, "food", True))
    assert ok(call(client, name, args))["result"]["total_fen"] == 3600
    bad = call(client, name, args | {"quantity": -1})
    assert bad.status_code == 422 and bad.json()["detail"]["fallback"]
    assert call(client, "bank.pay", {}).status_code == 404
    cases = ok(client.get(ROOT, params={"service": "travel", "case_id": "A14", "limit": 1}))
    assert cases["total"] > 0
    tool = cases["items"][0]["name"]
    assert "A14" in ok(client.get(f"{ROOT}/{tool}"))["case_ids"]
    assert client.get(ROOT, params={"case_id": "A21"}).status_code == 422


def test_map_disabled_removes_computed_arrival_from_travel(client):
    name = "travel.compare_modes"
    args = catalog.describe(name)["example_input"] | {"map_connected": True}
    ok(switch(client, "map", False))
    options = ok(call(client, name, args))["result"]["options"]
    assert options
    assert all(not opt.get("door_arrival") for opt in options)


def test_disabling_a_service_is_scoped_to_the_current_identity(browser):
    name = "food.price_breakdown"
    args = {"item_ref": "F11", "quantity": 1}
    sign_in(browser)
    enter(browser)
    ok(switch(browser, "food", False))
    other = TestClient(browser.app)
    try:
        sign_in(other, B)
        enter(other)
        assert ok(other.get(f"{ROOT}/{name}"))["connected"]
        assert ok(call(other, name, args))["result"]["total_fen"] == 3600
        assert call(browser, name, args).status_code == 409
    finally:
        other.close()


def test_catalog_sku_handoff_requires_real_scene_consent_and_bank_confirmation(client):
    from .conftest import say
    from .test_scene_shared import challenged, disclosure, face_request, postings, last_transaction

    shortlist = ok(call(client, "shop.walking_shortlist", {"max_fen": 35000, "size": "39"}))
    sku = shortlist["result"]["items"][0]["sku"]
    price = ok(call(client, "shop.price_breakdown", {"sku": sku, "quantity": 1}))["result"]["total_fen"]
    checkpoint = last_transaction()
    params = {"sku": sku, "size": "39", "quantity": 1, "address_ref": "address-demo", "grant_ref": "demo"}
    assert client.post("/api/scene/shop/quotes", json=params).status_code in (404, 409, 422)
    grant = ok(disclosure(client, "shop", sku))
    quote = ok(client.post("/api/scene/shop/quotes", json=params | {
        "address_ref": grant["subject_ref"], "grant_ref": grant["grant_ref"]}))
    assert quote["total_fen"] == price
    proposal = {"operation": quote["operation"], "ref": quote["quote_ref"], "ref_version": quote["version"],
                "session_id": say(client, "你好")["session_id"], "request_id": "mcp-catalog-test-shop",
                "grant_ref": grant["grant_ref"]}
    _, challenge = challenged(client, proposal)
    assert postings(checkpoint) == []
    receipt = ok(face_request(client, challenge))
    assert receipt["status"] == "succeeded"
    assert [p.amount_fen for p in postings(checkpoint) if p.direction == "out"] == [price]
    assert ok(face_request(client, challenge)) == receipt
    assert [p.amount_fen for p in postings(checkpoint) if p.direction == "out"] == [price]
