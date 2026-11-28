"""D13–D20 与出行供应方回调。网关集成另测，这里可独立复演每种供应方时序。"""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import clock
from app.db import Base, init_engine, new_session
from app.models import User
from app.routes import current_user_id, require_entry
from app.scenes import travel
from app.scenes.common import Disclosure, SceneOrder, connection, get_order, iso


@pytest.fixture
def client_travel(tmp_path):
    Base.metadata.create_all(init_engine(f"sqlite:///{tmp_path / 'travel.db'}"))
    with new_session() as db:
        db.add_all([User(id=1, name="甲", phone_masked="***1"), User(id=2, name="乙", phone_masked="***2")])
        db.commit()
    api = FastAPI()
    api.include_router(travel.router)
    api.dependency_overrides[require_entry] = lambda: None
    api.dependency_overrides[current_user_id] = lambda: 1
    with TestClient(api) as c:
        yield c


def start(c, key="draft"):
    data = {"from_place": "上海", "destination": "杭州", "budget_fen": 38000,
            "arrive_by": "14:00", "date": str(clock.now().date()+timedelta(days=3)), "request_id": key}
    r = c.post("/api/scene/trips", json=data)
    assert r.status_code == 200, r.text
    path = "/api/scene/trips/"+r.json()["trip_id"]
    with new_session() as db:
        db.add(Disclosure(id="grant-"+key, user_id=1, expires=clock.now()+timedelta(days=10), data={
            "recipient": "travel", "purpose": "ticketing", "fields": ["identity"], "subject_ref": "passenger",
            "context_ref": r.json()["trip_id"], "module_version": 1}))
        db.commit()
    return path


def inventory(c, path, mode):
    r = c.get(path+"/options", params={"mode": mode})
    assert r.status_code == 200, r.text
    return {o["variant"]: o for o in r.json()["options"]}


def quote(c, path, offer, intent="buy", **extra):
    body = {"offer_ref": offer["offer_ref"], "class_ref": offer["class_ref"],
            "intent": intent, "passenger_ref": "passenger", "grant_ref": "grant-draft", **extra}
    return c.post(path+"/quotes", json=body)


def settle(q):
    """Represent the call site immediately after a successful bank authorization."""
    with new_session() as db:
        d = travel.resolve(db, 1, q["operation"], q["quote_ref"], q["version"])
        oid = uuid4().hex
        result = travel.execute(db, 1, q["operation"], d, oid)
        order = {"order_id": oid, "trip_id": d["trip_id"], "operation": q["operation"],
                 "amount_fen": d["total_fen"], "details": d, **result}
        db.add(SceneOrder(id=oid, user_id=1, business_key=d["business_key"], data=order))
        db.commit()
        return order


def advance(**delta):
    clock.travel(timedelta(**delta))
    with new_session() as db:
        events = travel.tick(db, 1)
        db.commit()
    return events


def detail(c, path):
    r = c.get(path)
    assert r.status_code == 200, r.text
    return r.json()


def test_constraints_map_and_quote_invalidation(client_travel):
    c = client_travel
    path = start(c)
    opts = c.get(path+"/options").json()["options"]
    rail, air = opts[:2]
    assert [(x["estimated_total_fen"], x["door_arrival"][11:16], x["eligible"]) for x in (rail, air)] == [
        (35000, "13:25", True), (36500, "14:10", False)]
    old = quote(c, path, rail).json()
    res = c.patch(path, json={"expected_version": 1, "constraints": {"arrive_by": "14:30"}})
    assert res.status_code == 200 and res.json()["version"] == 2
    assert c.patch(path, json={"expected_version": 1, "budget_fen": 20000}).status_code == 409
    assert inventory(c, path, "air")["standard"]["eligible"]
    with new_session() as db:
        with pytest.raises(HTTPException) as exc:
            travel.resolve(db, 1, "trip.buy", old["quote_ref"])
        assert exc.value.status_code == 409
        connection(db, 1, "map").connected = False
        db.commit()
    unmapped = inventory(c, path, "rail")["standard"]
    assert not {"door_arrival", "estimated_total_fen", "transfer_fen", "on_time"} & unmapped.keys()
    assert unmapped["base_fen"] == 33800 and "未知" in unmapped["reason"]


def test_trip_mode_patch_and_legacy_constraints(client_travel):
    c = client_travel
    path = start(c)
    initial = detail(c, path)
    body = {**initial["constraints"], "request_id": "draft"}
    with new_session() as db:
        trip = db.get(travel.Trip, initial["trip_id"])
        trip.constraints = {k: v for k, v in trip.constraints.items() if k != "mode"}
        trip.original_constraints = dict(trip.constraints)
        db.commit()

    assert c.post("/api/scene/trips", json=body).json()["trip_id"] == initial["trip_id"]
    assert c.post("/api/scene/trips", json={**body, "mode": "rail"}).status_code == 409
    same = c.patch(path, json={"expected_version": 1, "mode": None})
    assert same.status_code == 200 and same.json()["version"] == 1
    assert detail(c, path)["constraints"]["mode"] is None
    assert {row["mode"] for row in c.get(path+"/options").json()["options"]} == {"rail", "air"}

    for version, changes, mode in (
        (1, {"mode": "rail"}, "rail"), (2, {"budget_fen": 42000}, "rail"),
        (3, {"mode": "air"}, "air"), (4, {"mode": None}, None),
    ):
        changed = c.patch(path, json={"expected_version": version, "constraints": changes})
        assert changed.status_code == 200 and changed.json()["version"] == version + 1
        result = c.get(path+"/options").json()
        assert result["constraints"]["mode"] == mode == detail(c, path)["constraints"]["mode"]
        assert {row["mode"] for row in result["options"]} == ({mode} if mode else {"rail", "air"})
        if mode:
            other = "air" if mode == "rail" else "rail"
            assert inventory(c, path, other) == {}
    assert c.patch(path, json={"expected_version": 5, "mode": "bus"}).status_code == 422


@pytest.mark.parametrize("mode", ["rail", "air"])
def test_alerts_waitlists_and_clock(client_travel, mode):
    c = client_travel
    path = start(c)
    items = inventory(c, path, mode)
    assert quote(c, path, items["unreleased"]).json()["sale_state"] == "not_on_sale"
    assert quote(c, path, items["no_waitlist"], "waitlist").status_code == 409
    expiry = iso(clock.now()+timedelta(hours=3))
    body = {"offer_ref": items["unreleased"]["offer_ref"], "kind": "on_sale", "request_id": "r", "expires_at": expiry}
    alert = c.post(path+"/alerts", json=body).json()
    assert c.post(path+"/alerts", json={**body, "request_id": "r2"}).json()["alert_ref"] == alert["alert_ref"]
    removable = c.post(path+"/alerts", json={**body, "request_id": "r3", "kind": "availability",
                                               "offer_ref": items["no_waitlist"]["offer_ref"]}).json()
    assert c.delete(path+"/alerts/"+removable["alert_ref"]).json()["state"] == "withdrawn"
    for variant in ("standby","standby_timeout"):
        q = quote(c, path, items[variant], "waitlist").json()
        assert q["total_fen"] == 0 and q["risk"] == "YELLOW"
        settle(q)
    assert c.delete(path+"/alerts/"+detail(c, path)["intents"][0]["intent_id"]).status_code == 404
    assert [e["state"] for e in advance(hours=1)] == ["notified"]
    assert advance(hours=1)[0]["state"] == "ready"
    assert advance(minutes=0) == []
    assert not detail(c, path)["tickets"]
    assert quote(c, path, items["standby"]).json()["total_fen"] == items["standby"]["base_fen"]
    assert len(advance(hours=2)) == 2
    assert {i["state"] for i in detail(c, path)["intents"]} == {"expired"}


@pytest.mark.parametrize(("variant", "intent"), [
    ("standard", "buy"), ("standby", "waitlist"), ("paid_standby", "waitlist"), ("presale", "presale"),
])
def test_ticketing_intents_require_disclosure(client_travel, variant, intent):
    c = client_travel
    path = start(c)
    opt = inventory(c, path, "rail")[variant]
    response = c.post(path + "/quotes", json={"offer_ref": opt["offer_ref"], "class_ref": opt["class_ref"],
                                              "intent": intent})
    assert response.status_code == 403 and response.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"


def test_hold_and_withdraw_without_disclosure(client):
    path, session = _bank_trip(client)
    opt = inventory(client, path, "rail")["standard"]
    refs = {"offer_ref": opt["offer_ref"], "class_ref": opt["class_ref"]}
    for intent in ("hold", "withdraw"):
        body = {**refs, "intent": intent}
        if intent == "withdraw":
            body["intent_id"] = detail(client, path)["intents"][0]["intent_id"]
        q = client.post(path + "/quotes", json=body).json()
        assert q["required_grants"] == [] and "grant_ref" not in q and "passenger_ref" not in q
        assert all(row[0] != "乘客" for row in q["rows"])
        _authorize(client, session, q, expected="YELLOW")
    assert detail(client, path)["intents"][0]["state"] == "withdrawn"
    assert _ledger_rows() == []


def test_free_waitlist_has_no_payment_source(client):
    path, session = _bank_trip(client)
    standby = inventory(client, path, "rail")["standby"]
    q = quote(client, path, standby, "waitlist", **_bank_grant(client, path)).json()
    assert q["total_fen"] == 0 and q["direction"] == "none"
    _authorize(client, session, q, expected="YELLOW")
    assert _ledger_rows() == []


def test_original_intents_after_edit_and_reopen(client_travel):
    c = client_travel
    path = start(c)
    items = inventory(c, path, "air")
    settle(quote(c, path, items["presale"], "presale").json())
    settle(quote(c, path, items["standard"], "hold").json())
    # 已保存的旧版意向只有 offer_ref 和原条件，重新读取时也应有完整快照。
    with new_session() as db:
        trip = db.get(travel.Trip, path.split("/")[-1])
        trip.intents = {key: {k: v for k, v in row.items() if k != "offer"} for key, row in trip.intents.items()}
        db.commit()
    c.patch(path, json={"expected_version": 1, "date": str(clock.now().date() + timedelta(days=5)),
                        "from_place": "南京", "destination": "北京"}).raise_for_status()
    assert inventory(c, path, "air")["standard"]["offer_ref"] != items["standard"]["offer_ref"]
    presale, hold = detail(c, path)["intents"]
    for it, original in ((presale, items["presale"]), (hold, items["standard"])):
        assert all(it["offer"][key] == original[key] for key in (
            "class_ref", "mode", "service_no", "base_fen", "depart_at", "arrive_at", "station_refs"))
    wd = c.post(path + "/quotes", json={"intent": "withdraw", "intent_id": hold["intent_id"],
                                        "offer_ref": hold["offer_ref"], "class_ref": hold["offer"]["class_ref"]}).json()
    assert settle(wd)["provider_state"] == "withdrawn"
    advance(hours=1)
    opt = presale["offer"]
    missing = c.post(path + "/quotes", json={"intent": "balance", "presale_order_ref": presale["order_id"],
                                             "offer_ref": opt["offer_ref"], "class_ref": opt["class_ref"]})
    assert missing.status_code == 403 and missing.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"
    q = quote(c, path, opt, "balance", presale_order_ref=presale["order_id"]).json()
    assert q["total_fen"] == opt["base_fen"] - presale["paid_fen"]
    assert settle(q)["provider_state"] == "issued"


@pytest.mark.parametrize("mode", ["rail","air"])
def test_hold_deposit_balance_and_withdraw(client_travel, mode):
    c = client_travel
    path = start(c)
    items = inventory(c, path, mode)
    free = quote(c, path, items["standard"], "hold").json()
    assert (free["direction"], free["total_fen"], free["risk"]) == ("none", 0, "YELLOW")
    settle(free)
    assert advance(minutes=30)[0]["state"] == "expired"
    dep = quote(c, path, items["presale"], "presale").json()
    assert dep["risk"] == "RED" and dep["total_fen"] == 5000 and dep["cancellation_loss_fen"] == 1000
    original = settle(dep)
    paid = quote(c, path, items["paid_standby"], "waitlist").json()
    separate = settle(paid)
    assert detail(c, path)["tickets"] == []
    assert quote(c, path, items["presale"], "balance", presale_order_ref="foreign").status_code == 404
    advance(minutes=30)
    balance = quote(c, path, items["presale"], "balance", presale_order_ref=original["order_id"]).json()
    assert balance["total_fen"] == items["presale"]["base_fen"]-5000
    assert balance["risk"] == "RED" and balance["parent_order_id"] == original["order_id"]
    assert quote(c, path, items["presale"], "buy").status_code == 409
    settle(balance)
    assert len(detail(c, path)["tickets"]) == 1
    active = next(i for i in detail(c, path)["intents"] if i["intent_id"] == separate["intent_id"])
    assert active["state"] == "waiting"
    wd = quote(c, path, items["paid_standby"], "withdraw", intent_id=active["intent_id"]).json()
    assert wd["risk"] == "RED" and wd["direction"] == "in" and wd["total_fen"] == 4000
    assert settle(wd)["provider_state"] == "withdrawn"


@pytest.mark.parametrize("mode", ["rail", "air"])
def test_issue_unknown_closes_only_free_intents_on_receipt(client_travel, mode):
    c = client_travel
    path = start(c)
    items = inventory(c, path, mode)
    settle(quote(c, path, items["standby"], "waitlist").json())
    settle(quote(c, path, items["paid_standby"], "waitlist").json())
    q = quote(c, path, items["pending_issue"]).json()
    assert q["risk"] == "RED" and q["total_fen"] == items["standard"]["base_fen"]
    original = settle(q)
    assert original["provider_state"] == "issuing" and not detail(c, path)["tickets"]
    assert quote(c, path, items["standard"]).status_code == 409
    with new_session() as db:
        o = get_order(db, 1, original["order_id"])
        assert travel.reconcile(db, 1, o) == {}
        clock.travel(timedelta(minutes=2))
        rec = travel.reconcile(db, 1, o)
        assert travel.reconcile(db, 1, o) == rec
        o.data = {**o.data, **rec}
        assert travel.reconcile(db, 1, o) == {}
        assert travel.execute(db, 1, q["operation"], q, o.id) == {}
        db.commit()
    result = detail(c, path)
    assert len(result["tickets"]) == 1 and rec["ticket_ref"] == result["tickets"][0]["ticket_ref"]
    assert [i["state"] for i in result["intents"]] == ["withdrawn", "waiting", "fulfilled"]
    assert quote(c, path, items["standard"]).status_code == 409


@pytest.mark.parametrize("mode", ["rail", "air"])
@pytest.mark.parametrize("op", ["change","refund"])
def test_original_ticket_aftersale(client_travel, mode, op):
    c = client_travel
    path = start(c)
    items = inventory(c, path, mode)
    original = settle(quote(c, path, items["standard"]).json())
    old = detail(c, path)
    ticket = old["tickets"][0]
    assert ticket["ticket_no"].startswith(ticket["service_no"] + "-") and ticket["ticket_no"] != ticket["ticket_ref"]
    assert datetime.fromisoformat(old["as_of"]) == clock.now().replace(tzinfo=clock.TZ)
    with new_session() as db:
        trip = db.get(travel.Trip, old["trip_id"])
        trip.tickets = {ticket["ticket_ref"]: {k: v for k, v in trip.tickets[ticket["ticket_ref"]].items() if k != "ticket_no"}}
        db.commit()
    assert detail(c, path)["tickets"][0]["ticket_no"] == ticket["ticket_no"]
    c.patch(path, json={"expected_version": 1, "from_place": "南京", "destination": "北京",
                        "date": str(clock.now().date() + timedelta(days=5))}).raise_for_status()
    candidates = c.get(path + "/options", params={"ticket_ref": original["ticket_ref"]}).json()["options"]
    assert candidates and {o["mode"] for o in candidates} == {mode}
    assert {o["offer_ref"] for o in candidates} == {
        o["offer_ref"] for o in items.values() if o["sale_state"] == "available" and o != items["standard"]}
    later = next(o for o in candidates if o["variant"] == "later")
    assert later == items["later"]
    other = start(c, "other")
    assert c.get(other + "/options", params={"ticket_ref": original["ticket_ref"]}).status_code == 404
    data = {"ticket_ref": original["ticket_ref"], "ticket_version": ticket["version"], "op": op}
    if op == "change":
        data.update(new_offer_ref=later["offer_ref"], class_ref=later["class_ref"])
    q = c.post(path+"/aftersale-quotes", json=data).json()
    assert q["parent_order_id"] == original["order_id"] and q["risk"] == "RED"
    out = settle(q)
    view = detail(c, path)
    if op == "refund":
        assert q["total_fen"] == items["standard"]["base_fen"]-1800 and q["direction"] == "in"
        assert view["transfers"] == [] and out["provider_state"] == "refund_accepted"
        with new_session() as db:
            assert travel.reconcile(db, 1, get_order(db, 1, out["order_id"]))["refund_ready"]
    else:
        assert q["total_fen"] == 3000 and q["direction"] == "out" and q["fee_fen"] == 1000
        assert out["ticket_ref"] != original["ticket_ref"]
        assert old["transfers"][0]["door_arrival"] != view["transfers"][0]["door_arrival"]
        refund = c.post(path+"/aftersale-quotes", json={"ticket_ref":out["ticket_ref"],"op":"refund"}).json()
        assert sum(p["amount_fen"] for p in refund["refund_parts"]) == refund["refund_fen"]
        assert {p["order_id"] for p in refund["refund_parts"]} == {original["order_id"],out["order_id"]}
    assert view["tickets"][0]["version"] == ticket["version"] + 1
    stale = c.post(path+"/aftersale-quotes", json=data)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "TICKET_VERSION_CHANGED"


@pytest.mark.parametrize("mode", ["rail", "air"])
def test_used_closed_window_and_ownership(client_travel, mode):
    c = client_travel
    path = start(c)
    opt = inventory(c, path, mode)["standard"]
    assert quote(c, path, opt, grant_ref="unknown").status_code == 409
    original = settle(quote(c, path, opt).json())
    params = {"ticket_ref":original["ticket_ref"],"op":"refund"}
    with new_session() as db:
        connection(db, 1, "travel").connected = False
        db.commit()
    stale = detail(c, path)
    clock.travel(timedelta(minutes=5))
    assert stale["stale"] and stale["orders"][0]["order_id"] == original["order_id"]
    assert detail(c, path)["as_of"] == stale["as_of"]
    assert c.post(path+"/aftersale-quotes", json=params).status_code == 409
    with new_session() as db:
        connection(db, 1, "travel").connected = True
        db.commit()
    c.app.dependency_overrides[current_user_id] = lambda: 2
    assert c.get(path).status_code == 404
    c.app.dependency_overrides[current_user_id] = lambda: 1
    clock.travel(travel._instant(opt["depart_at"])-clock.now()-timedelta(minutes=15))
    assert c.post(path+"/aftersale-quotes", json=params).json()["detail"]["code"] == "AFTERSALE_WINDOW_CLOSED"
    clock.travel(timedelta(minutes=15))
    assert c.post(path+"/aftersale-quotes", json=params).json()["detail"]["code"] == "TICKET_USED"


def _bank_trip(c):
    from .conftest import say

    session = say(c, "你好")["session_id"]
    req = {"from_place": "上海", "destination": "杭州", "budget_fen": 38000, "arrive_by": "14:00",
           "date": str(clock.now().date()+timedelta(days=3)), "request_id": "trip"}
    r = c.post("/api/scene/trips", json=req)
    assert r.status_code == 200, r.text
    tid = r.json()["trip_id"]
    return "/api/scene/trips/"+tid, session


def _bank_grant(c, path):
    passenger = c.get("/api/scene/profile-refs", params={"kind":"passenger"}).json()["items"][0]["ref"]
    r = c.post("/api/scene/disclosures", json={"recipient":"travel", "purpose":"ticketing", "fields":["identity"],
               "subject_ref":passenger, "context_ref":path.rsplit("/",1)[-1], "allow":True, "request_id":uuid4().hex})
    assert r.status_code == 200, r.text
    return {"passenger_ref":passenger, "grant_ref":r.json()["grant_ref"]}


def _proposal_card(c, session, q, expected="RED"):
    req = {"operation":q["operation"], "ref":q["quote_ref"], "ref_version":q["version"], "trip_id":q["trip_id"],
           "session_id":session, "request_id":uuid4().hex}
    response = c.get("/api/scene/funding-sources", params={"operation": q["operation"], "ref": q["quote_ref"]})
    assert response.status_code == 200, response.text
    funding = response.json()
    if q["direction"] == "out":
        assert funding["requires_source"] is True and funding["default_ref"] == "debit"
        req["source_ref"] = "debit"
    else:
        assert funding == {"requires_source": False, "default_ref": None, "sources": []}
    if q.get("grant_ref"):
        req["grant_ref"] = q["grant_ref"]
    prop = c.post("/api/scene/proposals", json=req)
    assert prop.status_code == 200, prop.text
    assert c.post("/api/scene/proposals", json=req).json()["action_id"] == prop.json()["action_id"]
    card = prop.json()["card"]
    assert card["level"] == expected
    return card


def _authorize(c, session, q, expected="RED"):
    from .conftest import confirm_only
    from .helpers import pass_auth

    card = _proposal_card(c, session, q, expected)
    auth = confirm_only(c, card).json()
    assert auth["status"] == "awaiting_auth", auth
    result = pass_auth(c, auth["card"])
    assert result["status"] == "succeeded", result
    confirm_only(c, card)
    return result


def _ledger_rows():
    from sqlalchemy import select

    from app.models import Transaction

    with new_session() as db:
        rows = db.scalars(select(Transaction).where(Transaction.channel == "agent", Transaction.category == "交通出行")
                          .order_by(Transaction.id))
        return [(r.direction,r.amount_fen) for r in rows]


def test_chat_booking_starts_new_trip_after_ticket_is_issued(client):
    from .conftest import say

    turn = say(client, "帮我买明天上海到杭州的高铁票，最晚14:00，预算380元")
    sid = turn["session_id"]
    original = turn["cards"][0]["scene_data"]
    path = f"/api/scene/trips/{original['trip_id']}"
    passenger = _bank_grant(client, path)
    item = inventory(client, path, "rail")["standard"]
    _authorize(client, sid, quote(client, path, item, **passenger).json())
    issued = detail(client, path)
    assert [ticket["state"] for ticket in issued["tickets"]] == ["issued"]

    card, = say(client, "帮我买明天上海到杭州的机票，最晚14:00，预算800元", sid)["cards"]
    new = card["scene_data"]
    assert new["trip_id"] != original["trip_id"] and new["constraints"]["mode"] == "air"
    assert new["constraints"]["budget_fen"] == 80000
    after = detail(client, path)
    assert after["version"] == issued["version"] and after["constraints"] == issued["constraints"]
    assert after["tickets"] == issued["tickets"]


@pytest.mark.parametrize("mode", ["rail","air"])
def test_bank_auth_issue_and_refund_once(client, mode):
    from .helpers import ledger_ok

    path, session = _bank_trip(client)
    p = _bank_grant(client, path)
    item = inventory(client, path, mode)["pending_issue"]
    q = quote(client, path, item, **p).json()
    assert _ledger_rows() == []
    _authorize(client, session, q)
    assert _ledger_rows() == [("out", item["base_fen"])]
    view = detail(client, path)
    assert view["tickets"] == []
    original = view["orders"][0]
    url = "/api/scene/orders/"+original["order_id"]
    assert client.get(url).json()["provider_state"] == "issuing"
    client.post("/dev/fast-forward", json={"hours":1}).raise_for_status()
    issued = client.get(url).json()
    assert issued["provider_state"] == "issued" and issued["bank_state"] == "paid"
    assert client.get(url).json()["ticket_ref"] == issued["ticket_ref"]
    r = client.post(path+"/aftersale-quotes", json={"ticket_ref":issued["ticket_ref"],"op":"refund"})
    assert r.status_code == 200, r.text
    _authorize(client, session, r.json())
    child = next(o for o in detail(client, path)["orders"] if o["operation"] == "trip.refund")
    assert (child["provider_state"],child["bank_state"]) == ("refund_accepted","refund_pending")
    assert _ledger_rows() == [("out", item["base_fen"])]
    refund_url = "/api/scene/orders/"+child["order_id"]
    assert client.get(refund_url).json()["bank_state"] == "refunded"
    assert client.get(refund_url).json()["refund_fen"] == item["base_fen"]-1800
    assert _ledger_rows() == [("out", item["base_fen"]), ("in", item["base_fen"]-1800)]
    assert ledger_ok(client)


@pytest.mark.parametrize("mode", ["rail","air"])
def test_bank_deposit_and_balance_refund_allocation(client, mode):
    from .helpers import ledger_ok

    path, session = _bank_trip(client)
    p = _bank_grant(client, path)
    item = inventory(client, path, mode)["presale"]
    _authorize(client, session, quote(client, path, item, "presale", **p).json())
    parent = detail(client, path)["orders"][0]
    assert _ledger_rows() == [("out", 5000)]
    r = client.post("/dev/fast-forward", json={"hours":1})
    assert r.status_code == 200, r.text
    assert any(e.get("type") == "trip.ready" for e in r.json()["events"])
    q = quote(client, path, item, "balance", presale_order_ref=parent["order_id"], **_bank_grant(client,path)).json()
    _authorize(client, session, q)
    price = item["base_fen"]
    assert _ledger_rows() == [("out",5000),("out",price-5000)]
    ticket = detail(client, path)["tickets"][0]
    after = client.post(path+"/aftersale-quotes", json={"ticket_ref":ticket["ticket_ref"],"op":"refund"}).json()
    assert len(after["refund_parts"]) == 2 and after["total_fen"] == price-1800
    _authorize(client, session, after)
    child = next(o for o in detail(client, path)["orders"] if o["operation"] == "trip.refund")
    refund = client.get("/api/scene/orders/"+child["order_id"]).json()
    assert refund["bank_state"] == "refunded" and _ledger_rows()[2:] == [("in",price-5000),("in",3200)]
    assert ledger_ok(client)



@pytest.mark.parametrize("mode", ["rail","air"])
def test_bank_original_ticket_change_only_charges_difference(client, mode):
    from .helpers import ledger_ok

    path, session = _bank_trip(client)
    p = _bank_grant(client, path)
    items = inventory(client, path, mode)
    item, later = items["standard"], items["later"]
    _authorize(client, session, quote(client, path, item, **p).json())
    original = detail(client, path)
    req = {"ticket_ref":original["tickets"][0]["ticket_ref"], "op":"change",
           "new_offer_ref":later["offer_ref"], "class_ref":later["class_ref"]}
    q = client.post(path+"/aftersale-quotes", json=req).json()
    _authorize(client, session, q)
    assert client.post(path+"/aftersale-quotes", json=req).status_code == 409
    now = detail(client, path)
    assert now["transfers"][0]["door_arrival"] != original["transfers"][0]["door_arrival"]
    assert [t["state"] for t in now["tickets"]] == ["exchanged","issued"]
    assert _ledger_rows() == [("out",item["base_fen"]),("out",3000)]
    cheaper = client.post(path + "/aftersale-quotes", json={
        "ticket_ref": now["tickets"][-1]["ticket_ref"], "op": "change",
        "new_offer_ref": item["offer_ref"], "class_ref": item["class_ref"],
    }).json()
    assert cheaper["direction"] == "in" and cheaper["refund_fen"] == 1000
    _proposal_card(client, session, cheaper)
    assert ledger_ok(client)


@pytest.mark.parametrize(("variant", "intent"), [("presale", "presale"), ("paid_standby", "waitlist")])
def test_bank_expired_deposit_blocks_repurchase_until_refund(client, variant, intent):
    path, session = _bank_trip(client)
    item = inventory(client, path, "rail")[variant]
    _authorize(client, session, quote(client, path, item, intent, **_bank_grant(client, path)).json())
    client.post("/dev/fast-forward", json={"hours": 5}).raise_for_status()
    parent = detail(client, path)["intents"][0]
    assert parent["state"] == "expired"
    grant = _bank_grant(client, path)
    denied = quote(client, path, item, **grant)
    assert denied.status_code == 409 and denied.json()["detail"]["ref"] == parent["order_id"]
    assert quote(client, path, item, "balance", presale_order_ref=parent["order_id"], **grant).status_code == 409
    withdraw = client.post(path + "/quotes", json={"intent": "withdraw", "intent_id": parent["intent_id"],
                                                   "offer_ref": item["offer_ref"], "class_ref": item["class_ref"]}).json()
    assert withdraw["required_grants"] == [] and withdraw["risk"] == "RED"
    _authorize(client, session, withdraw)
    assert quote(client, path, item, **grant).status_code == 409
    assert _ledger_rows() == [("out", 5000)]
    refund = detail(client, path)["orders"][-1]
    assert detail(client, "/api/scene/orders/" + refund["order_id"])["bank_state"] == "refunded"
    _authorize(client, session, quote(client, path, item, **grant).json())
    assert _ledger_rows() == [("out", 5000), ("in", 4000), ("out", item["base_fen"])]


def test_bank_waitlist_ready_invalidates_prior_withdrawal(client):
    from .conftest import confirm_only
    from .helpers import pass_auth

    path, session = _bank_trip(client)
    item = inventory(client, path, "rail")["paid_standby"]
    _authorize(client, session, quote(client, path, item, "waitlist", **_bank_grant(client, path)).json())
    clock.travel(timedelta(hours=2, seconds=-4))
    parent = detail(client, path)["intents"][0]
    grant = _bank_grant(client, path)
    assert parent["state"] == "waiting"
    old = quote(client, path, item, "withdraw", intent_id=parent["intent_id"], **grant).json()
    auth = confirm_only(client, _proposal_card(client, session, old)).json()
    assert auth["status"] == "awaiting_auth"
    clock.travel(timedelta(seconds=6))
    assert pass_auth(client, auth["card"])["status"] == "invalidated"
    view = detail(client, path)
    assert view["intents"][0]["state"] == "ready" and len(view["orders"]) == 1
    assert _ledger_rows() == [("out", 5000)]
    fresh = quote(client, path, item, "withdraw", intent_id=parent["intent_id"], **grant).json()
    assert fresh["parent_intent_version"] > old["parent_intent_version"]
    _authorize(client, session, fresh)
    assert detail(client, path)["intents"][0]["state"] == "withdrawn"


def test_buy_and_balance_share_ticket_selection(client_travel):
    c = client_travel
    path = start(c)
    rail = inventory(c, path, "rail")["presale"]
    air = inventory(c, path, "air")["standard"]
    deposit = quote(c, path, rail, "presale").json()
    parent = settle(deposit)
    advance(hours=1)
    balance = quote(c, path, rail, "balance", presale_order_ref=parent["order_id"]).json()
    buy = quote(c, path, air).json()
    assert balance["intent_key"] == buy["intent_key"] != deposit["intent_key"]
    assert balance["business_key"] != buy["business_key"]
