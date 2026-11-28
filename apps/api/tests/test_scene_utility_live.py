"""REQ-0007 A10–A13: public HTTP flows backed by the seeded bank and utility databases."""

from sqlalchemy import select

from app.config import get_settings
from app.db import new_session
from app.models import Account, Transaction
from app.scenes.utility_provider import UtilityBill, UtilityMeter
from .conftest import confirm_only, say
from .helpers import ledger_ok, pass_face


UTILITY = "/api/scene/utility"
PROPOSALS = "/api/scene/proposals"
ORDERS = "/api/scene/orders"
RULES = UTILITY + "/rules"
METER = UTILITY + "/meters/M06"


def ok(response):
    assert response.is_success, response.text
    return response.json()


def forward(client, at):
    result = ok(client.post("/dev/fast-forward", json={"to": at + "+08:00"}))
    return [e for e in result["events"] if e.get("domain") == "utility"]


def bill(client, household, period="2026-11"):
    rows = ok(client.get(f"{UTILITY}/accounts/{household}/bills", params={"period": period}))
    item, = rows["bills"]
    return item


def proposal(session, operation, ref, version, request):
    return {"session_id": session, "operation": operation, "ref": ref, "ref_version": version,
            "source_ref": "debit", "request_id": request}


def challenge(client, card):
    assert card["level"] == "YELLOW"
    result = ok(confirm_only(client, card))
    assert result["status"] == "awaiting_auth"
    return result["card"]


def orders(client):
    return ok(client.get(ORDERS, params={"domain": "utility"}))["items"]


def funds():
    """Current debit balance and all utility payments for this user, including other sources."""
    uid = get_settings().demo_user_id
    with new_session() as db:
        debit = db.scalars(select(Account).where(Account.user_id == uid, Account.kind == "debit")).one()
        rows = db.execute(select(Transaction.txn_no, Transaction.account_id, Transaction.direction,
                                 Transaction.amount_fen, Transaction.status).join(Account).where(
            Account.user_id == uid, Transaction.channel == "agent", Transaction.category == "生活缴费"))
        return debit.balance_fen, set(rows), debit.id


def assert_payment(client, before, order, amount):
    balance, transactions, debit_id = before
    assert (order["bank_state"], order["amount_fen"], order["source_ref"]) == ("paid", amount, "debit")
    assert funds() == (balance - amount, transactions | {
        (order["receipt_ref"], debit_id, "out", amount, "succeeded")}, debit_id)
    assert ledger_ok(client)


def test_a10_selected_bill_only_and_repeated_monthly_scans(client):
    forward(client, "2026-11-01T09:00")
    entry = ok(client.get(UTILITY + "/accounts"))
    assert entry["current_period"] == "2026-10"
    accounts = entry["accounts"]
    households = [a["household_ref"] for a in accounts if a["billing_type"] == "postpaid"]
    assert set(households) == {"HH-W", "HH-E"}
    assert [a["meter_ref"] for a in accounts if a["billing_type"] == "prepaid"] == ["M06"]
    original_transactions = funds()[1]
    rule = ok(client.post(RULES, json={"scope_refs": households, "trigger": {"type": "monthly", "day": 5},
                                      "request_id": "monthly-bills"}))
    november = forward(client, "2026-11-05T09:00")
    assert sorted((e["bill_ref"], e["due_fen"]) for e in november) == [("E11", 8500), ("W11", 4200)]
    assert forward(client, "2026-11-05T09:00") == []
    water = bill(client, "HH-W")
    electricity = bill(client, "HH-E")
    assert water["status"] == electricity["status"] == "unpaid"
    before = funds()
    assert before[1] == original_transactions
    session = say(client, "你好")["session_id"]
    body = proposal(session, "utility.pay", electricity["bill_ref"], electricity["version"], "pay-e11")
    proposed = ok(client.post(PROPOSALS, json=body))
    assert ok(client.post(PROPOSALS, json=body)) == proposed
    auth = challenge(client, proposed["card"])
    assert funds() == before and orders(client) == []
    assert pass_face(client, auth)["status"] == "succeeded"
    order, = orders(client)
    url = ORDERS + "/" + order["order_id"]
    pending = ok(client.get(url))
    assert pending["provider_state"] == "pending"
    assert bill(client, "HH-E")["status"] == "processing"
    assert_payment(client, before, pending, 8500)
    for _ in range(2):
        forward(client, "2026-11-05T09:02")
        settled = ok(client.get(url))
        assert (settled["provider_state"], settled["receipt_ref"]) == ("settled", pending["receipt_ref"])
        assert_payment(client, before, settled, 8500)
    paid = bill(client, "HH-E")
    assert (paid["status"], paid["order_id"]) == ("settled", order["order_id"])
    assert bill(client, "HH-W") == water
    december = forward(client, "2026-12-05T09:00")
    assert ok(client.get(UTILITY + "/accounts"))["current_period"] == "2026-11"
    assert len(december) == 2 and {e["household_ref"] for e in december} == set(households)
    assert all(e["period"] == "2026-12" and e["bill_ref"] not in {"W11", "E11"} for e in december)
    assert forward(client, "2026-12-05T09:00") == []
    reminders = ok(client.get(RULES))["reminders"]
    assert len(reminders) == len({e["event_key"] for e in reminders}) == 4
    assert all(e["rule_id"] == rule["rule_id"] for e in reminders)
    # H15 also runs the ordinary bank calendar across months. Compare utility receipts here.
    assert funds()[1] == before[1] | {(pending["receipt_ref"], before[2], "out", 8500, "succeeded")}
    assert len(orders(client)) == 1


def test_a11_original_debit_and_bill_revision_after_confirmation(client):
    forward(client, "2026-11-05T09:00")
    session = say(client, "你好")["session_id"]
    before = funds()
    settled, accepted = (bill(client, h, "2026-09") for h in ("HH-W", "HH-E"))
    assert settled["status"] == "settled" and accepted["auto_debit_state"] == "accepted"
    for prior in (settled, accepted):
        ref = prior["bill_ref"]
        blocked = client.post(PROPOSALS, json=proposal(session, "utility.pay", ref, prior["version"], ref))
        assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "BILL_NOT_PAYABLE"
        assert bill(client, prior["household_ref"], prior["period"]) == prior
    original = bill(client, "HH-E")
    assert (original["bill_ref"], original["version"], original["due_fen"]) == ("E11", 1, 8500)
    body = proposal(session, "utility.pay", "E11", 1, "v1")
    old_card = ok(client.post(PROPOSALS, json=body))["card"]
    auth = challenge(client, old_card)
    # Simulate an unsolicited provider correction between H07 confirmation and H08 verification.
    with new_session() as db:
        row = db.get(UtilityBill, (get_settings().demo_user_id, "E11"))
        row.version, row.due_fen = 2, 9200
        db.commit()
    assert pass_face(client, auth)["status"] == "invalidated"
    assert funds() == before and orders(client) == []
    corrected = bill(client, "HH-E")
    assert (corrected["version"], corrected["due_fen"], corrected["status"]) == (2, 9200, "unpaid")
    fresh = ok(client.post(PROPOSALS, json={**body, "ref_version": corrected["version"], "request_id": "v2"}))["card"]
    assert fresh["action_id"] != old_card["action_id"] and fresh["digest"] != old_card["digest"]
    new_auth = challenge(client, fresh)
    assert funds() == before
    assert pass_face(client, new_auth)["status"] == "succeeded"
    order, = orders(client)
    assert_payment(client, before, order, 9200)
    forward(client, "2026-11-05T09:02")
    assert bill(client, "HH-E")["order_id"] == order["order_id"]
    assert ok(client.get(ORDERS + "/" + order["order_id"]))["provider_state"] == "settled"
    assert_payment(client, before, order, 9200)


def test_a12_pending_topup_reconciles_one_receipt_and_one_meter_credit(client):
    forward(client, "2026-11-05T09:00")
    initial = ok(client.get(METER))
    assert initial["balance_fen"] == 1600 and 5000 in initial["denoms_fen"]
    assert initial["status"] == "active" and "pending_topup" not in initial
    before = funds()
    url = UTILITY + "/topup-quotes"
    selection = {"meter_ref": "M06", "version": initial["version"], "denom_fen": 5000}
    wrong = client.post(url, json={**selection, "meter_ref": "HH-E"})
    assert wrong.status_code == 404
    quote = ok(client.post(url, json=selection))
    assert (quote["total_fen"], quote["projected_balance_fen"]) == (5000, 6600)
    session = say(client, "你好")["session_id"]
    body = proposal(session, "utility.topup", quote["quote_ref"], quote["version"], "topup-50")
    card = ok(client.post(PROPOSALS, json=body))["card"]
    auth = challenge(client, card)
    assert funds() == before and orders(client) == [] and ok(client.get(METER)) == initial
    assert pass_face(client, auth)["status"] == "succeeded"
    order, = orders(client)
    detail_url = ORDERS + "/" + order["order_id"]
    for _ in range(2):
        forward(client, "2026-11-05T09:00")
        pending = ok(client.get(detail_url))
        assert (pending["provider_state"], pending["projected_balance_fen"]) == ("pending", 6600)
        assert pending.get("actual_balance_fen") is None
        assert ok(client.get(METER)) == {**initial, "status": "topup_pending", "pending_topup": {
            "amount_fen": 5000, "accepted_at": "2026-11-05T09:00:00+08:00"}}
        retry = client.post(url, json=selection)
        assert retry.status_code == 409
        assert retry.json()["detail"]["code"] == "TOPUP_PENDING"
        assert retry.json()["detail"]["ref"] == order["order_id"]
        assert_payment(client, before, pending, 5000)
    for _ in range(2):
        forward(client, "2026-11-05T09:02")
        credited = ok(client.get(detail_url))
        assert (credited["provider_state"], credited["actual_balance_fen"]) == ("credited", 6600)
        assert (credited["receipt_ref"], credited["provider_order_ref"]) == (order["receipt_ref"], order["provider_order_ref"])
        reading = ok(client.get(METER))
        assert reading["status"] == "active" and "pending_topup" not in reading
        assert (reading["balance_fen"], reading["version"]) == (6600, initial["version"] + 1)
        assert reading["read_at"] == credited["read_at"] and reading["read_at"] != initial["read_at"]
        assert_payment(client, before, credited, 5000)
    # Provider policy changes independently of the bank. A valid denomination now breaches its cap.
    with new_session() as db:
        db.get(UtilityMeter, (get_settings().demo_user_id, "M06")).max_balance_fen = 10000
        db.commit()
    blocked = client.post(url, json={**selection, "version": reading["version"]})
    assert blocked.status_code == 422 and blocked.json()["detail"]["code"] == "METER_BALANCE_LIMIT"
    assert len(orders(client)) == 1 and ok(client.get(METER))["balance_fen"] == 6600
    assert_payment(client, before, credited, 5000)


def test_a11_original_auto_debit_accepted_while_bank_card_awaits_face(client):
    forward(client, "2026-11-05T09:00")
    item = bill(client, "HH-E")
    session = say(client, "你好")["session_id"]
    body = proposal(session, "utility.pay", item["bill_ref"], item["version"], "before-auto-debit")
    before = funds()
    auth = challenge(client, ok(client.post(PROPOSALS, json=body))["card"])
    # The institution accepts its own debit without changing the bill amount or version.
    with new_session() as db:
        db.get(UtilityBill, (get_settings().demo_user_id, item["bill_ref"])).auto_debit_state = "accepted"
        db.commit()
    assert pass_face(client, auth)["status"] == "invalidated"
    rejected = client.post(PROPOSALS, json={**body, "request_id": "after-auto-debit"})
    assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "BILL_NOT_PAYABLE"
    assert bill(client, "HH-E") == {**item, "auto_debit_state": "accepted"}
    assert orders(client) == [] and funds() == before and ledger_ok(client)


def test_a13_rule_pause_disconnect_and_restore_preserve_receipt(client):
    forward(client, "2026-11-05T09:00")
    bill(client, "HH-E")
    session = say(client, "你好")["session_id"]
    body = proposal(session, "utility.pay", "E11", 1, "receipt-before-disconnect")
    card = ok(client.post(PROPOSALS, json=body))["card"]
    assert pass_face(client, challenge(client, card))["status"] == "succeeded"
    order, = orders(client)
    detail_url = ORDERS + "/" + order["order_id"]
    forward(client, "2026-11-05T09:02")
    assert ok(client.get(detail_url))["provider_state"] == "settled"
    before = funds()
    trigger = {"type": "low_balance", "threshold_fen": 1500, "scan_time": "09:30"}
    setup = {"scope_refs": ["M06"], "trigger": trigger, "request_id": "meter-reminder"}
    rule = ok(client.post(RULES, json=setup))
    assert ok(client.post(RULES, json=setup)) == rule
    url = RULES + "/" + rule["rule_id"]
    assert forward(client, "2026-11-05T09:30") == []
    updated = ok(client.patch(url, json={"expected_version": rule["version"],
                                        "trigger": {**trigger, "threshold_fen": 2000, "scan_time": "10:00"}}))
    paused = ok(client.patch(url, json={"expected_version": updated["version"], "state": "paused"}))
    assert paused["next_due_at"] is None
    previous = ok(client.get(RULES))["reminders"]
    assert previous == []
    assert forward(client, "2026-11-06T09:30") == []
    assert ok(client.get(RULES))["reminders"] == previous
    resumed = ok(client.patch(url, json={"expected_version": paused["version"], "state": "active"}))
    saved = ok(client.get(RULES))["reminders"]
    notice, = saved
    assert (notice["meter_ref"], notice["balance_fen"], notice["rule_id"]) == ("M06", 1600, rule["rule_id"])
    # This water bill will first become due for scanning while the module is disconnected.
    monthly = ok(client.post(RULES, json={"scope_refs": ["HH-W"], "trigger": {"type": "monthly", "day": 7},
                                         "request_id": "water-on-seventh"}))
    switch = "/api/mcp/connections"
    module, = (i for i in ok(client.get(switch))["items"] if i["module"] == "utility")
    off = ok(client.put(switch + "/utility", json={"expected_version": module["version"], "connected": False}))["item"]
    assert client.get(METER).status_code == 409
    assert forward(client, "2026-11-07T09:30") == []
    stale = ok(client.get(detail_url))
    assert stale["stale"] and stale["receipt_ref"] == order["receipt_ref"] and stale["bank_state"] == "paid"
    offline = ok(client.get(RULES))
    assert {r["rule_id"]: r for r in offline["rules"]} == {r["rule_id"]: r for r in (resumed, monthly)}
    assert offline["reminders"] == saved
    ok(client.put(switch + "/utility", json={"expected_version": off["version"], "connected": True}))
    assert ok(client.get(METER))["balance_fen"] == 1600
    restored = ok(client.get(RULES))["reminders"]
    assert len(restored) == 2 and notice in restored
    water, = (e for e in restored if e["rule_id"] == monthly["rule_id"])
    assert (water["bill_ref"], water["period"], water["due_fen"]) == ("W11", "2026-11", 4200)
    for _ in range(2):
        assert forward(client, "2026-11-07T09:30") == []
        assert ok(client.get(RULES))["reminders"] == restored
    detail = ok(client.get(detail_url))
    assert not detail["stale"] and detail["receipt_ref"] == order["receipt_ref"]
    assert len(orders(client)) == 1 and funds()[1] == before[1] and ledger_ok(client)
