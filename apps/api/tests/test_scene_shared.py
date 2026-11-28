"""REQ-0007 A01–A05、A19：通过银行 HTTP 入口验收共享服务，并独立核对资金流水。"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import clock
from app.auth import pay_password
from app.config import get_settings
from app.db import new_session
from app.models import Account, AuditLog, ChatMessage, Transaction, WishPot
from app.scenes.common import SceneOrder
from app.tools.automation import pot_lock
from .conftest import confirm, confirm_only, enter, say
from .helpers import ledger_ok, pass_face, sms_code, verify
from .test_account_session import B, browser, sign_in


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def connections(client):
    return ok(client.get("/api/mcp/connections"))


def switch(client, module, enabled, version=None):
    if version is None:
        version = next(i["version"] for i in connections(client)["items"] if i["module"] == module)
    return client.put(f"/api/mcp/connections/{module}", json={"connected": enabled, "expected_version": version})


def last_transaction():
    with new_session() as db:
        return db.scalar(select(func.max(Transaction.id))) or 0


def postings(after):
    with new_session() as db:
        return db.execute(select(Transaction.account_id, Transaction.direction, Transaction.amount_fen)
                          .where(Transaction.id > after).order_by(Transaction.id)).all()


def account_id(uid, kind="debit"):
    with new_session() as db:
        return db.scalars(select(Account.id).where(Account.user_id == uid, Account.kind == kind)).one()


def seed_pot(uid, purpose, amount):
    debit = account_id(uid)
    with new_session() as db:
        pot_id = pot_lock(db, {"from_account_id": debit, "amount_fen": amount, "purpose": purpose},
                          idempotency_key=uuid4().hex, user_id=uid)["pot_id"]
        pot_account = db.get(WishPot, pot_id).account_id
        db.commit()
    return pot_id, pot_account


def disclosure(client, recipient, context, *, allow=True, **overrides):
    ticket = recipient == "travel"
    kind = "passenger" if ticket else "address"
    subject = ok(client.get("/api/scene/profile-refs", params={"kind": kind}))["items"][0]["ref"]
    payload = {"recipient": recipient, "purpose": "ticketing" if ticket else "delivery",
               "fields": ["identity" if ticket else "address"], "subject_ref": subject,
               "context_ref": context, "allow": allow, "request_id": uuid4().hex}
    return client.post("/api/scene/disclosures", json=payload | overrides)


def shop_quote(client, permission):
    return client.post("/api/scene/shop/quotes", json={"sku": "S303", "size": "39", "quantity": 1,
                       "address_ref": permission["subject_ref"], "grant_ref": permission.get("grant_ref", "")})


def shoes(client):
    return ok(shop_quote(client, ok(disclosure(client, "shop", "S303"))))


def new_trip(client):
    return ok(client.post("/api/scene/trips", json={
        "from_place": "上海", "destination": "杭州", "budget_fen": 38000,
        "date": str(clock.now().date() + timedelta(days=3)), "arrive_by": "14:00", "request_id": uuid4().hex,
    }))["trip_id"]


def proposal(quote, session, **extra):
    payload = {"operation": quote["operation"], "ref": quote["quote_ref"], "ref_version": quote["version"],
               "session_id": session, "request_id": uuid4().hex}
    if quote.get("grant_ref"):
        payload["grant_ref"] = quote["grant_ref"]
    return payload | extra


def submit(client, body):
    return client.post("/api/scene/proposals", json=body)


def sources(client, quote):
    return client.get("/api/scene/funding-sources", params={"operation": quote["operation"], "ref": quote["quote_ref"]})


def orders(client):
    return ok(client.get("/api/scene/orders"))["items"]


def detail(client, oid):
    return client.get(f"/api/scene/orders/{oid}")


def challenged(client, body):
    action = ok(submit(client, body))
    outcome = ok(confirm_only(client, action["card"]))
    assert outcome["status"] == "awaiting_auth"
    return action, outcome["card"]


def face_request(client, auth):
    return client.post(f"/api/auth/challenges/{auth['challenge_id']}/verify",
                       json={"factor": "face", "value": "face-ok:" + auth["digest"]})


def race(left, right):
    barrier = Barrier(2, timeout=10)

    def run(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, call) for call in (left, right)]
        return [f.result(timeout=30) for f in futures]


def test_a01_first_cards_without_opening_settings_and_explicit_reset(client):
    checkpoint = last_transaction()
    for module, text in (("food", "午餐预算40元，12:30送到"), ("shop", "网购步行鞋，预算350元"),
                         ("utility", "查家庭水电费"), ("travel", "三天后去杭州出差，14:00到会场，预算380元")):
        card = say(client, text)["cards"][0]
        assert card["scene"] == module and card["options"], card
    view = connections(client)
    assert view["connected_count"] == view["total"] == 6
    assert len(set(view["groups"])) == 2
    assert {i["group"] for i in view["items"]} == set(view["groups"])
    assert {i["module"] for i in view["items"]} == {"calendar", "map", "travel", "food", "shop", "utility"}
    assert all(i["connected"] and i["version"] >= 1 and i["scenes"] for i in view["items"])
    assert postings(checkpoint) == []
    ok(switch(client, "shop", False))
    ok(client.post("/dev/seed"))
    enter(client)
    assert connections(client)["connected_count"] == 6


def test_a02_switch_versions_new_session_and_new_quote(browser):
    sign_in(browser)
    enter(browser)
    before = connections(browser)
    quote = shoes(browser)
    body = proposal(quote, say(browser, "你好")["session_id"], source_ref="debit")
    _, auth = challenged(browser, body)
    initial = next(i["version"] for i in before["items"] if i["module"] == "shop")
    off = ok(switch(browser, "shop", False, initial))
    assert off["connected_count"] == 5 and off["item"]["version"] > initial
    assert [i for i in off["items"] if i["module"] != "shop"] == [i for i in before["items"] if i["module"] != "shop"]
    assert ok(switch(browser, "shop", False, initial))["item"] == off["item"]
    conflict = switch(browser, "shop", True, initial)
    assert conflict.status_code == 409 and conflict.json()["detail"]["current_version"] == off["item"]["version"]
    gap, = say(browser, "网购步行鞋")["cards"]
    assert (gap["type"], gap["module"], gap["scene"], gap["required"]) == ("mcp_gap", "shop", "shop", True)
    assert gap["text"] == "网购服务未连接，请到 设置 › MCP 连接 查看。"
    assert say(browser, "午餐40元，12:30送到")["cards"][0]["options"]
    assert connections(browser)["connected_count"] == 5
    other = TestClient(browser.app)
    try:
        sign_in(other, B)
        enter(other)
        assert connections(other)["connected_count"] == 6
    finally:
        other.close()
    checkpoint = last_transaction()
    assert ok(switch(browser, "shop", True))["connected_count"] == 6
    assert sources(browser, quote).status_code == 409
    stale = face_request(browser, auth)
    assert stale.status_code == 409 or ok(stale)["status"] in {"invalidated", "failed"}
    assert postings(checkpoint) == [] and orders(browser) == []
    fresh = shoes(browser)
    assert fresh["quote_ref"] != quote["quote_ref"]
    assert ok(sources(browser, fresh))["default_ref"] == "debit"


def test_disconnected_service_invalidates_confirmation_with_one_full_stop(client):
    quote = shoes(client)
    action = ok(submit(client, proposal(quote, say(client, "你好")["session_id"])))
    ok(switch(client, "shop", False))
    result = ok(confirm_only(client, action["card"]))
    assert result["status"] == "invalidated"
    assert result["card"]["text"] == "网购服务未连接，请到 设置 › MCP 连接 查看。本次授权已作废，请重新发起。"


@pytest.mark.parametrize("stop", ["cancel", "failed_factors"])
def test_a04_cancel_or_failed_factors_release_funds_without_payment(client, stop):
    quote = shoes(client)
    available = ok(sources(client, quote))["sources"][0]["available_fen"]
    checkpoint = last_transaction()
    action, auth = challenged(client, proposal(quote, say(client, "你好")["session_id"], source_ref="debit"))
    assert action["card"]["level"] == "YELLOW" and auth["mode"] == "any"
    assert ok(sources(client, quote))["sources"][0]["available_fen"] == available - quote["total_fen"]
    if stop == "cancel":
        assert ok(client.post(f"/api/actions/{action['action_id']}/cancel"))["status"] == "cancelled"
    else:
        for _ in range(auth["attempts_left"]):
            result = verify(client, auth, "face", "sample-face-mismatch")
        assert result["status"] == "cancelled"
    assert face_request(client, auth).status_code == 409
    assert ok(sources(client, quote))["sources"][0]["available_fen"] == available
    assert orders(client) == [] and postings(checkpoint) == []


def test_a04_original_pot_and_concurrent_refund_reconciliation(client):
    pot_id, pot_account = seed_pot(get_settings().demo_user_id, "网购", 30000)
    quote = shoes(client)
    choices = ok(sources(client, quote))
    pot, = [row for row in choices["sources"] if row["type"] == "pot" and row["eligible"]]
    assert choices["requires_source"] is True and choices["default_ref"] == "debit" and pot["available_fen"] == 30000
    session = say(client, "你好")["session_id"]
    checkpoint = last_transaction()
    old, auth = challenged(client, proposal(quote, session, source_ref="debit"))
    fresh = ok(submit(client, proposal(quote, session, source_ref="pot", pot_id=pot_id)))
    assert old["digest"] != fresh["digest"]
    stale = face_request(client, auth)
    assert stale.status_code == 409 or ok(stale)["status"] == "invalidated"
    assert postings(checkpoint) == []
    assert ok(confirm(client, fresh["card"]))["status"] == "succeeded"
    original, = orders(client)
    oid = original["order_id"]
    assert original["source_ref"] == pot["source_ref"]
    assert postings(checkpoint) == [(pot_account, "out", 26900)]
    refund = ok(client.post(f"/api/scene/orders/{oid}/cancel-quote", json={}))
    assert refund["original_source"] == pot["source_ref"] and refund["refund_fen"] == 26900
    assert ok(sources(client, refund)) == {"requires_source": False, "default_ref": None, "sources": []}
    body = proposal(refund, session)
    rejected = submit(client, body | {"source_ref": "debit"})
    assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "SOURCE_FIXED"
    action = ok(submit(client, body))
    assert ok(confirm(client, action["card"]))["status"] == "succeeded"
    assert ok(submit(client, body))["action_id"] == action["action_id"]
    child, = [o for o in orders(client) if o["parent_order_id"] == oid]
    assert child["bank_state"] == "refund_pending"
    assert postings(checkpoint) == [(pot_account, "out", 26900)]
    for response in race(lambda: detail(client, oid), lambda: detail(client, child["order_id"])):
        assert ok(response)["bank_state"] == "refunded"
    assert ok(detail(client, oid))["refund_fen"] == ok(detail(client, child["order_id"]))["refund_fen"] == 26900
    assert not ok(client.post(f"/api/scene/orders/{oid}/cancel-quote", json={}))["cancellable"]
    assert postings(checkpoint) == [(pot_account, "out", 26900), (pot_account, "in", 26900)]
    assert len(orders(client)) == 2 and ledger_ok(client)


def test_a04_ineligible_and_foreign_pots_cannot_fund_order(browser):
    uid = sign_in(browser)["user"]["id"]
    enter(browser)
    short_id, _ = seed_pot(uid, "网购", 26899)
    wrong_use_id, _ = seed_pot(uid, "出差交通", 30000)
    other = TestClient(browser.app)
    try:
        other_uid = sign_in(other, B)["user"]["id"]
        foreign_id, _ = seed_pot(other_uid, "网购", 30000)
    finally:
        other.close()
    checkpoint = last_transaction()
    quote = shoes(browser)
    choices = ok(sources(browser, quote))
    pots = {p["source_ref"]: p for p in choices["sources"] if p["type"] == "pot"}
    assert choices["default_ref"] == "debit" and "pot:" + foreign_id not in pots
    session = say(browser, "你好")["session_id"]
    for pid in (short_id, wrong_use_id):
        p = pots["pot:" + pid]
        assert p["eligible"] is False and p["reason"]
        assert submit(browser, proposal(quote, session, source_ref="pot", pot_id=pid)).status_code == 409
    assert submit(browser, proposal(quote, session, source_ref="pot", pot_id=foreign_id)).status_code == 404
    assert submit(browser, proposal(quote, session, source_ref="pot")).status_code == 422
    for override in ({"amount_fen": 1}, {"risk": "GREEN"}):
        assert submit(browser, proposal(quote, session, source_ref="debit", **override)).status_code == 422
    assert orders(browser) == [] and postings(checkpoint) == []


def test_a05_refusing_revokes_permission_and_grants_are_scoped(client):
    checkpoint = last_transaction()
    shop = ok(disclosure(client, "shop", "S303"))
    quote = ok(shop_quote(client, shop))
    _, auth = challenged(client, proposal(quote, say(client, "你好")["session_id"]))
    minimal = {"recipient": "shop", "purpose": "delivery", "context_ref": "S303", "allow": False, "request_id": "deny"}
    denied = ok(client.post("/api/scene/disclosures", json=minimal))
    assert ok(client.post("/api/scene/disclosures", json=minimal)) == denied
    assert client.post("/api/scene/disclosures", json=minimal | {"allow": True, "request_id": "allow"}).status_code == 422
    assert denied["status"] == "withheld" and not denied.get("grant_ref")
    assert shop_quote(client, shop).status_code == 409
    stale = face_request(client, auth)
    assert stale.status_code == 409 or ok(stale)["status"] in {"invalidated", "failed"}
    for recipient, context in (("food", "F11"), ("shop", "S301")):
        other = ok(disclosure(client, recipient, context))
        assert shop_quote(client, other).status_code == 409
    assert ok(client.get("/api/scene/shop/items", params={"category": "shoes"}))["items"]
    assert orders(client) == [] and postings(checkpoint) == []


def test_a03_a05_manual_lunch_after_refusing_address(client):
    ok(switch(client, "calendar", False))
    checkpoint = last_transaction()
    turn = say(client, "午餐预算40元")
    question = turn["cards"][0]
    assert question["scene"] == "food" and question["type"] == "mcp_gap" and not question["required"]
    options = say(client, "12:30前送到", turn["session_id"])["cards"][0]["scene_data"]["eligible"]
    assert [o["total_fen"] for o in options] == [3600, 3200]
    item = options[0]["item_ref"]
    withheld = ok(disclosure(client, "food", item, allow=False))
    assert withheld["status"] == "withheld" and not withheld.get("grant_ref")
    # 即使手工重放之前的许可，餐厅仍不能使用已撤销的地址。
    permitted = ok(disclosure(client, "food", item))
    assert ok(disclosure(client, "food", item, allow=False))["status"] == "withheld"
    body = {"item_ref": item, "spec": "standard", "quantity": 1, "address_ref": permitted["subject_ref"],
            "grant_ref": permitted["grant_ref"], "budget_fen": 4000,
            "deliver_before": clock.now().replace(hour=12, minute=30, tzinfo=clock.TZ).isoformat()}
    assert client.post("/api/scene/food/quotes", json=body).status_code == 409
    assert orders(client) == [] and postings(checkpoint) == []


def test_a03_a05_a19_red_ticket_bank_receipt_survives_provider_disconnect(client):
    checkpoint = last_transaction()
    ok(switch(client, "calendar", False))
    ok(switch(client, "map", False))
    tid = new_trip(client)
    path = f"/api/scene/trips/{tid}"
    choices = ok(client.get(path + "/options"))["options"]
    assert {o["mode"] for o in choices} == {"rail", "air"}
    assert all(o["base_fen"] > 0 and o.get("door_arrival") is None and o.get("on_time") is None for o in choices)
    rail = next(o for o in choices if o["mode"] == "rail" and o["variant"] == "pending_issue")
    denied = ok(disclosure(client, "travel", tid, allow=False))
    assert denied["status"] == "withheld"
    ticket = {"offer_ref": rail["offer_ref"], "class_ref": rail["class_ref"], "intent": "buy",
              "passenger_ref": denied["subject_ref"]}
    stopped = client.post(path + "/quotes", json=ticket)
    assert stopped.status_code in (403, 409) and stopped.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"
    assert orders(client) == [] and postings(checkpoint) == []
    grant = ok(disclosure(client, "travel", tid))["grant_ref"]
    quote = ok(client.post(path + "/quotes", json=ticket | {"grant_ref": grant}))
    body = proposal(quote, say(client, "你好")["session_id"], grant_ref=grant, source_ref="debit", trip_id=tid)
    action, auth = challenged(client, body)
    assert action["card"]["level"] == "RED" and auth["mode"] == "all"
    assert pass_face(client, auth)["status"] == "awaiting_auth"
    assert postings(checkpoint) == []
    assert verify(client, auth, "sms", sms_code(auth["challenge_id"]))["status"] == "succeeded"
    original, = orders(client)
    oid = original["order_id"]
    assert original["receipt_ref"] and (original["bank_state"], original["provider_state"]) == ("paid", "issuing")
    ok(switch(client, "travel", False))
    assert client.post(path + "/quotes", json=ticket | {"grant_ref": grant}).status_code == 409
    for _ in range(2):
        history = ok(detail(client, oid))
        assert history["stale"] and history["receipt_ref"] == original["receipt_ref"] and history["bank_state"] == "paid"
    clock.travel(timedelta(minutes=2))
    ok(switch(client, "travel", True))
    for _ in range(2):
        settled = ok(detail(client, oid))
        assert settled["provider_state"] == "issued" and settled["receipt_ref"] == original["receipt_ref"]
    assert len(ok(client.get(path))["tickets"]) == 1 and len(orders(client)) == 1
    assert postings(checkpoint) == [(account_id(get_settings().demo_user_id), "out", 33800)]


def test_a04_a05_password_instead_of_face_stays_in_bank_verifier(client, monkeypatch):
    uid = get_settings().demo_user_id
    value = "740619"
    monkeypatch.setenv("DEMO_PAY_PASSWORD_HASH", pay_password.make_verifier(uid, value))
    get_settings.cache_clear()
    session = say(client, "网购步行鞋")["session_id"]
    checkpoint = last_transaction()
    action, auth = challenged(client, proposal(shoes(client), session, source_ref="debit"))
    assert action["card"]["level"] == "YELLOW" and auth["mode"] == "any"
    result = verify(client, auth, "pay_password", value)
    assert result["status"] == "succeeded" and result["card"]["authorization"]["factors"] == ["pay_password"]
    original, = orders(client)
    surfaces = [result, original, ok(detail(client, original["order_id"]))]
    with new_session() as db:
        surfaces += list(db.scalars(select(ChatMessage.content).where(ChatMessage.session_id == session)))
        surfaces += list(db.scalars(select(SceneOrder.data).where(SceneOrder.user_id == uid)))
        surfaces += list(db.scalars(select(AuditLog.payload).where(AuditLog.trace_id == action["trace_id"])))
    # 不把不透明散列或订单号中偶然出现的连续数字当成回显的因子。
    assert not re.search(rf"(?<![0-9a-zA-Z]){value}(?![0-9a-zA-Z])", json.dumps(surfaces, ensure_ascii=False))
    assert postings(checkpoint) == [(account_id(uid), "out", 26900)]


@pytest.mark.parametrize("recipient,kind", [("shop", "address"), ("travel", "passenger")])
def test_a05_profile_and_disclosure_request_id_are_per_person(browser, recipient, kind):
    sign_in(browser)
    enter(browser)
    other = TestClient(browser.app)
    try:
        sign_in(other, B)
        enter(other)
        def refs(c):
            items = ok(c.get("/api/scene/profile-refs", params={"kind": kind}))["items"]
            assert all(i["verified"] and i["masked_label"] for i in items)
            return {i["ref"] for i in items}

        own_refs, other_refs = refs(browser), refs(other)
        assert own_refs and other_refs and own_refs.isdisjoint(other_refs)
        context = new_trip(browser) if recipient == "travel" else "S303"
        other_context = new_trip(other) if recipient == "travel" else "S303"
        mine = ok(disclosure(browser, recipient, context, request_id="event-1"))
        assert ok(disclosure(browser, recipient, context, request_id="event-1")) == mine
        assert disclosure(browser, recipient, context, allow=False, request_id="event-1").status_code == 409
        assert disclosure(other, recipient, other_context, subject_ref=mine["subject_ref"]).status_code == 404
        theirs = ok(disclosure(other, recipient, other_context, request_id="event-1"))
        assert theirs["grant_ref"] != mine["grant_ref"] and theirs["subject_ref"] in other_refs
    finally:
        other.close()


def test_a19_two_sessions_one_purchase_and_owner_only_recovery(browser):
    uid = sign_in(browser)["user"]["id"]
    enter(browser)
    second = TestClient(browser.app, cookies=browser.cookies)
    other = TestClient(browser.app)
    try:
        enter(second)
        sign_in(other, B)
        enter(other)
        quote = shoes(browser)
        own_session, next_session, foreign_session = [say(c, "你好")["session_id"] for c in (browser, second, other)]
        assert own_session != next_session
        body = proposal(quote, own_session, source_ref="debit")
        second_body = proposal(quote, next_session, source_ref="debit")
        checkpoint = last_transaction()
        assert sources(other, quote).status_code == 404
        assert submit(other, proposal(quote, foreign_session)).status_code == 404
        assert submit(browser, proposal(quote, foreign_session)).status_code == 404
        assert other.post("/api/plans/sync", json={"session_id": own_session}).status_code == 404
        assert ok(second.post("/api/plans/sync", json={"session_id": next_session}))["cards"] == []
        actions = [ok(r) for r in race(lambda: submit(browser, body), lambda: submit(second, second_body))]
        first, replay = actions
        assert first["action_id"] == replay["action_id"] and first["digest"] == replay["digest"]
        assert ok(submit(browser, body)) == first
        assert submit(browser, body | {"session_id": next_session}).status_code == 409
        assert confirm_only(other, first["card"]).status_code == 404
        assert other.post(f"/api/actions/{first['action_id']}/cancel").status_code == 404
        auth = ok(confirm_only(browser, first["card"]))["card"]
        assert face_request(other, auth).status_code == 404
        assert postings(checkpoint) == []
        results = race(lambda: face_request(browser, auth), lambda: face_request(second, auth))
        result, repeated = map(ok, results)
        assert result["status"] == "succeeded" and result == repeated
        original, = orders(second)
        oid = original["order_id"]
        assert result["card"]["order_id"] == oid
        assert face_request(other, auth).status_code == 404
        assert say(other, "查看最近的订单")["cards"] == []
        assert ok(detail(second, oid))["receipt_ref"] == original["receipt_ref"] and original["bank_state"] == "paid"
        assert orders(other) == [] and detail(other, oid).status_code == 404
        assert other.get("/api/scene/orders", params={"cursor": oid}).status_code == 404
        assert other.post(f"/api/scene/orders/{oid}/cancel-quote", json={}).status_code == 404
        assert postings(checkpoint) == [(account_id(uid), "out", 26900)]
    finally:
        second.close()
        other.close()
