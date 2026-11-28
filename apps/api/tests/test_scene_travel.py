"""D13–D20 与出行供应方回调。网关集成另测，这里可独立复演每种供应方时序。"""

from datetime import timedelta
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
    data = {"ticket_ref": original["ticket_ref"], "op": op}
    if op == "change":
        data.update(new_offer_ref=items["later"]["offer_ref"], class_ref=items["later"]["class_ref"])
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
    assert c.post(path+"/aftersale-quotes", json=data).status_code == 409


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
    assert detail(c, path)["stale"] and detail(c, path)["orders"][0]["order_id"] == original["order_id"]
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
