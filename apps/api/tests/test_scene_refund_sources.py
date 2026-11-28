"""核对出行支付的跨会话授权互斥和分笔原路退款。"""
from uuid import uuid4

from sqlalchemy import select

from app.db import new_session
from app.models import PendingAction, Transaction
from .conftest import confirm_only, say
from .helpers import pass_auth
from .test_scene_shared import face_request, seed_pot
from .test_scene_travel import _authorize, _bank_grant, _bank_trip, _ledger_rows, _proposal_card, detail, inventory, quote


def test_new_flight_in_other_session_invalidates_waiting_rail_balance(client):
    path, session = _bank_trip(client)
    rail = inventory(client, path, "rail")["presale"]
    air = inventory(client, path, "air")["standard"]
    _authorize(client, session, quote(client, path, rail, "presale", **_bank_grant(client, path)).json())
    original = detail(client, path)["orders"][0]
    client.post("/dev/fast-forward", json={"hours": 1}).raise_for_status()
    grant = _bank_grant(client, path)
    balance = quote(client, path, rail, "balance", presale_order_ref=original["order_id"], **grant).json()
    original_card = _proposal_card(client, session, balance)
    old = confirm_only(client, original_card).json()
    flight = quote(client, path, air, **grant).json()
    other = say(client, "你好")["session_id"]
    _authorize(client, other, flight)
    assert face_request(client, old["card"]).status_code == 409
    with new_session() as db:
        assert db.get(PendingAction, original_card["action_id"]).status == "invalidated"
    assert _ledger_rows() == [("out", 5000), ("out", air["base_fen"])]
    assert len(detail(client, path)["tickets"]) == 1


def test_deposit_and_balance_show_each_actual_refund_source(client):
    path, session = _bank_trip(client)
    pot, pot_account = seed_pot(1, "出差交通", 6000)
    option = inventory(client, path, "rail")["presale"]
    q = quote(client, path, option, "presale", **_bank_grant(client, path)).json()
    proposal = client.post("/api/scene/proposals", json={
        "operation": q["operation"], "ref": q["quote_ref"], "ref_version": q["version"],
        "trip_id": q["trip_id"], "session_id": session, "request_id": uuid4().hex, "source_ref": "pot:" + pot})
    assert proposal.is_success, proposal.text
    auth = confirm_only(client, proposal.json()["card"]).json()
    assert pass_auth(client, auth["card"])["status"] == "succeeded"
    original = detail(client, path)["orders"][0]["order_id"]
    assert client.post("/dev/fast-forward", json={"hours": 1}).is_success
    final = quote(client, path, option, "balance", presale_order_ref=original, **_bank_grant(client, path)).json()
    _authorize(client, session, final)
    ticket = detail(client, path)["tickets"][0]["ticket_ref"]
    after = client.post(path + "/aftersale-quotes", json={"ticket_ref": ticket, "op": "refund"}).json()
    _authorize(client, session, after)
    refund = next(o for o in detail(client, path)["orders"] if o["operation"] == "trip.refund")
    url = "/api/scene/orders/" + refund["order_id"]
    res = client.get(url).json()
    assert res["source_ref"] == "multiple"
    parts = {p["source_ref"]: p for p in res["refund_sources"]}
    assert {k: p["amount_fen"] for k, p in parts.items()} == {"debit": 28800, "pot:" + pot: 3200}
    assert all(p["status"] == "credited" for p in parts.values())
    assert client.get(url).json()["refund_sources"] == res["refund_sources"]
    with new_session() as db:
        rows = db.scalars(select(Transaction).where(Transaction.txn_no.in_([p["receipt_ref"] for p in parts.values()]))).all()
        assert len(rows) == 2
        assert sum(t.amount_fen for t in rows if t.account_id == pot_account and t.direction == "in") == 3200
