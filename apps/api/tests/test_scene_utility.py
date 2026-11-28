from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import clock
from app.config import get_settings
from app.db import new_session
from app.models import Transaction
from app.scenes import utility, utility_provider as provider
from app.scenes.common import connection
from .conftest import confirm, say


BASE = "/api/scene/utility"


def call(client, method, path, **kwargs):
    response = client.request(method, BASE + path, **kwargs)
    assert response.is_success, response.text
    return response.json()


def scan(at):
    clock.travel(datetime.fromisoformat(at) - clock.now())
    with new_session() as db:
        events = utility.tick(db, get_settings().demo_user_id)
        db.commit()
    return events


def new_rule(client, scopes, trigger, request="R"):
    payload = {"scope_refs": scopes, "trigger": trigger, "request_id": request}
    return call(client, "POST", "/rules", json=payload)


def quote(client):
    return call(client, "POST", "/topup-quotes", json={"meter_ref": "M06", "version": 1, "denom_fen": 5000})


def txn_count(db):
    return db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.channel == "agent", Transaction.category == "生活缴费"))


def test_bills_across_periods_and_original_debit(client):
    scan("2026-11-01T09:00")
    rows = call(client, "GET", "/accounts")["accounts"]
    assert [a["billing_type"] for a in rows] == ["postpaid", "postpaid", "prepaid"]
    scopes = [a["household_ref"] for a in rows[:2]]
    new_rule(client, scopes, {"type": "monthly", "day": 5})
    events = scan("2026-11-05T09:00")
    assert {(e["bill_ref"], e["due_fen"]) for e in events} == {("W11", 4200), ("E11", 8500)}
    assert not scan("2026-11-05T09:00")
    assert not call(client, "GET", "/accounts/HH-W/bills", params={"period": "2026-12"})["bills"]
    uid = get_settings().demo_user_id
    with new_session() as db:
        details = utility.resolve(db, uid, "utility.pay", "E11", 1)
        assert details["total_fen"] == 8500
        bill = db.get(provider.UtilityBill, (uid, "E11"))
        bill.due_fen, bill.version = 9200, 2  # 机构更正回传，确认卡仍引用 v1。
        with pytest.raises(HTTPException) as stale:
            utility.resolve(db, uid, "utility.pay", "E11", 1)
        assert stale.value.detail["current_version"] == 2
        updated = utility.resolve(db, uid, "utility.pay", "E11", 2)
        assert updated["total_fen"] == 9200
        result = utility.execute(db, uid, "utility.pay", updated, "order-elec")
        assert result["provider_state"] == "pending"
        assert utility.execute(db, uid, "utility.pay", updated, "order-elec") == result
        db.commit()
    assert call(client, "GET", "/accounts/HH-E/bills", params={"period": "2026-11"})["bills"][0]["status"] == "processing"
    scan("2026-11-05T09:02")
    assert call(client, "GET", "/accounts/HH-E/bills", params={"period": "2026-11"})["bills"][0]["status"] == "settled"
    assert call(client, "GET", "/accounts/HH-W/bills", params={"period": "2026-11"})["bills"][0]["status"] == "unpaid"
    for scope in scopes:
        prior = call(client, "GET", f"/accounts/{scope}/bills", params={"period": "2026-09"})["bills"][0]
        with new_session() as db, pytest.raises(HTTPException) as error:
            utility.resolve(db, uid, "utility.pay", prior["bill_ref"], prior["version"])
        assert error.value.detail["code"] == "BILL_NOT_PAYABLE"
    next_period = scan("2026-12-05T09:00")
    assert len(next_period) == 2
    assert all(e["period"] == "2026-12" and e["bill_ref"] not in ("W11", "E11") for e in next_period)
    assert len(call(client, "GET", "/rules")["reminders"]) == 4


def test_meter_late_reply_is_applied_once(client):
    reading = call(client, "GET", "/meters/M06")
    assert reading["balance_fen"] == 1600 and reading["denoms_fen"] == [3000, 5000]
    selected = quote(client)
    assert selected["total_fen"] == 5000 and selected["projected_balance_fen"] == 6600
    uid = get_settings().demo_user_id
    with new_session() as db:
        details = utility.resolve(db, uid, "utility.topup", selected["quote_ref"], 1)
        first = utility.execute(db, uid, "utility.topup", details, "meter-order")
        assert utility.execute(db, uid, "utility.topup", details, "meter-order") == first
        assert utility.reconcile(db, uid, SimpleNamespace(id="meter-order"))["provider_state"] == "pending"
        db.commit()
    assert call(client, "GET", "/meters/M06")["balance_fen"] == 1600
    blocked = client.post(BASE + "/topup-quotes", json={"meter_ref": "M06", "version": 1, "denom_fen": 3000})
    assert blocked.status_code == 409 and blocked.json()["detail"]["ref"] == "meter-order"
    clock.travel(timedelta(minutes=1))
    credited = call(client, "GET", "/meters/M06")
    assert (credited["status"], credited["balance_fen"], credited["version"]) == ("active", 6600, 2)
    assert "pending_topup" not in credited
    with new_session() as db:
        result = utility.reconcile(db, uid, SimpleNamespace(id="meter-order"))
        assert result["provider_state"] == "credited" and result["actual_balance_fen"] == 6600
        assert utility.reconcile(db, uid, SimpleNamespace(id="meter-order")) == result
        assert db.scalar(select(func.count()).select_from(provider.UtilitySubmission)) == 1
        db.commit()
    assert call(client, "GET", "/meters/M06") == credited


def test_topup_revalidates_binding_limit_and_owner(client):
    original = quote(client)
    uid = get_settings().demo_user_id
    with new_session() as db:
        reading = provider.meter(db, uid, "M06")
        reading.max_balance_fen = 6000
        db.commit()
    req = {"meter_ref": "M06", "version": 1, "denom_fen": 5000}
    assert client.post(BASE + "/topup-quotes", json=req).json()["detail"]["code"] == "METER_BALANCE_LIMIT"
    with new_session() as db, pytest.raises(HTTPException) as error:
        utility.resolve(db, uid, "utility.topup", original["quote_ref"], 1)
    assert error.value.detail["code"] == "METER_BALANCE_LIMIT"
    assert client.post(BASE + "/topup-quotes", json={**req, "meter_ref": "M06-U2"}).status_code == 404
    assert client.post(BASE + "/topup-quotes", json={**req, "denom_fen": 100}).status_code == 422
    with new_session() as db:
        provider.meter(db, uid, "M06").household_ref = "HH-E"
        db.commit()
    assert client.get(BASE + "/meters/M06").json()["detail"]["code"] == "METER_BINDING_MISMATCH"


def test_rules_idempotency_pause_reconnect_and_low_episode(client):
    scan("2026-11-01T09:00")
    with new_session() as db:
        original_count = txn_count(db)
    trigger = {"type": "low_balance", "threshold_fen": 2000, "scan_time": "09:30"}
    rule = new_rule(client, ["M06"], trigger)
    assert new_rule(client, ["M06"], trigger) == rule
    conflict = {"scope_refs": ["M06"], "trigger": {**trigger, "threshold_fen": 2500}, "request_id": "R"}
    assert client.post(BASE + "/rules", json=conflict).status_code == 409
    url = "/rules/" + rule["rule_id"]
    updated = call(client, "PATCH", url, json={"expected_version": 1, "trigger": conflict["trigger"]})
    assert updated["version"] == 2
    assert client.patch(BASE + url, json={"expected_version": 1, "state": "paused"}).status_code == 409
    paused = call(client, "PATCH", url, json={"expected_version": 2, "state": "paused"})
    assert paused["next_due_at"] is None
    assert not scan("2026-11-02T09:30")
    call(client, "PATCH", url, json={"expected_version": 3, "state": "active"})
    assert len(call(client, "GET", "/rules")["reminders"]) == 1
    assert not scan("2026-11-03T09:30")
    uid = get_settings().demo_user_id
    with new_session() as db:
        module = connection(db, uid, "utility")
        module.connected, module.version = False, module.version + 1
        db.commit()
    assert client.get(BASE + "/meters/M06").status_code == 409
    assert not scan("2026-11-10T09:30")
    assert call(client, "GET", "/rules")["rules"][0]["rule_id"] == rule["rule_id"]
    with new_session() as db:
        module = connection(db, uid, "utility")
        module.connected, module.version = True, module.version + 1
        db.commit()
    assert not scan("2026-11-10T09:31")  # 同一段低余额，恢复关联也不重复提醒。
    with new_session() as db:
        read = provider.meter(db, uid, "M06")
        read.balance_fen, read.version = 6600, 2
        db.commit()
    assert not scan("2026-11-11T09:30")
    with new_session() as db:
        read = provider.meter(db, uid, "M06")
        read.balance_fen, read.version = 1200, 3
        db.commit()
    assert [e["balance_fen"] for e in scan("2026-11-12T09:30")] == [1200]
    with new_session() as db:
        assert db.scalar(select(func.count()).select_from(provider.UtilitySubmission)) == 0
        assert txn_count(db) == original_count


@pytest.mark.parametrize("operation,expected,completed", [
    ("utility.pay", 8500, "settled"), ("utility.topup", 5000, "credited"),
])
def test_authorized_payment_and_original_order_http(client, operation, expected, completed):
    forward = client.post("/dev/fast-forward", json={"to": "2026-11-05T09:00:00+08:00"})
    assert forward.is_success, forward.text
    if operation == "utility.pay":
        selected = call(client, "GET", "/accounts/HH-E/bills", params={"period": "2026-11"})["bills"][0]
        ref = selected["bill_ref"]
    else:
        selected = quote(client)
        ref = selected["quote_ref"]
    session_id = say(client, "你好")["session_id"]
    body = {"operation": operation, "ref": ref, "ref_version": selected["version"], "session_id": session_id,
            "request_id": "selected-utility", "source_ref": "debit"}
    with new_session() as db:
        before = txn_count(db)
    proposal = client.post("/api/scene/proposals", json=body)
    assert proposal.is_success, proposal.text
    assert client.post("/api/scene/proposals", json=body).json() == proposal.json()
    with new_session() as db:
        assert txn_count(db) == before
    result = confirm(client, proposal.json()["card"])
    assert result.is_success, result.text
    items = client.get("/api/scene/orders", params={"domain": "utility"}).json()["items"]
    assert len(items) == 1
    order = items[0]
    assert (order["bank_state"], order["provider_state"], order["amount_fen"]) == ("paid", "pending", expected)
    order_url = "/api/scene/orders/" + order["order_id"]
    assert client.get(order_url).json()["provider_state"] == "pending"
    replay = confirm(client, proposal.json()["card"])
    assert replay.status_code == 409 and replay.json()["detail"] == "这笔业务已办完，请查看原回执。"
    forward = client.post("/dev/fast-forward", json={"hours": 1})
    assert forward.is_success, forward.text
    for _ in range(2):
        detail = client.get(order_url).json()
        assert detail["provider_state"] == completed and detail["receipt_ref"] == order["receipt_ref"]
    if operation == "utility.topup":
        assert call(client, "GET", "/meters/M06")["balance_fen"] == 6600
    else:
        assert call(client, "GET", "/accounts/HH-W/bills", params={"period": "2026-11"})["bills"][0]["status"] == "unpaid"
    with new_session() as db:
        assert txn_count(db) == before + 1


def test_amended_bill_requires_a_new_bank_confirmation(client):
    scan("2026-11-05T09:00")
    call(client, "GET", "/accounts/HH-E/bills", params={"period": "2026-11"})
    body = {"operation": "utility.pay", "ref": "E11", "ref_version": 1, "session_id": say(client, "你好")["session_id"],
            "request_id": "original-bill", "source_ref": "debit"}
    original = client.post("/api/scene/proposals", json=body)
    assert original.is_success, original.text
    with new_session() as db:
        bill = db.get(provider.UtilityBill, (get_settings().demo_user_id, "E11"))
        bill.version, bill.due_fen = 2, 9200
        before = txn_count(db)
        db.commit()
    # 机构在银行确认前回传更正版，重复提交旧卡不得产生原单。
    confirm(client, original.json()["card"])
    assert client.get("/api/scene/orders", params={"domain": "utility"}).json()["items"] == []
    with new_session() as db:
        assert txn_count(db) == before
    second = client.post("/api/scene/proposals", json={**body, "ref_version": 2, "request_id": "corrected-bill"})
    assert second.is_success, second.text
    assert second.json()["action_id"] != original.json()["action_id"]
    assert confirm(client, second.json()["card"]).is_success
    items = client.get("/api/scene/orders", params={"domain": "utility"}).json()["items"]
    assert len(items) == 1 and items[0]["amount_fen"] == 9200


def test_clock_and_connection_http_emit_each_current_bill_once(client):
    def forward(when):
        response = client.post("/dev/fast-forward", json={"to": when})
        assert response.is_success, response.text
        return [e for e in response.json()["events"] if e.get("type") == "utility.bill"]

    forward("2026-11-01T09:00:00+08:00")
    new_rule(client, ["HH-W", "HH-E"], {"type": "monthly", "day": 5})
    assert {e["bill_ref"] for e in forward("2026-11-05T09:00:00+08:00")} == {"W11", "E11"}
    assert not forward("2026-11-05T09:00:00+08:00")
    url = "/api/mcp/connections/utility"
    disabled = client.put(url, json={"expected_version": 1, "connected": False})
    assert disabled.is_success, disabled.text
    assert not forward("2027-01-06T09:00:00+08:00")
    restored = client.put(url, json={"expected_version": 2, "connected": True})
    assert restored.is_success, restored.text
    assert call(client, "GET", "/accounts")["current_period"] == "2027-01"
    reminders = call(client, "GET", "/rules")["reminders"]
    assert sorted(e["period"] for e in reminders) == ["2026-11", "2026-11", "2027-01", "2027-01"]
    assert not forward("2027-01-06T09:00:00+08:00")
