from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select

from app import clock
from app.config import get_settings
from app.core_mock import shops
from app.db import new_session
from app.models import Account, LedgerEntry, Transaction
from app.scenes import commerce
from app.scenes.common import get_order, iso
from .conftest import confirm, confirm_only, say


def _payload(response):
    assert response.status_code == 200, response.text
    return response.json()


def _uid():
    return get_settings().demo_user_id


def _debit():
    with new_session() as db:
        account = db.scalar(select(Account).where(Account.user_id == _uid(), Account.kind == "debit"))
        last_transaction = db.scalar(select(func.max(Transaction.id))) or 0
        return account.id, account.balance_fen, last_transaction


def _new_ledger_rows(last_transaction):
    with new_session() as db:
        txns = db.scalars(select(Transaction).where(Transaction.id > last_transaction).order_by(Transaction.id)).all()
        assert db.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.txn_id > last_transaction)) == 2 * len(txns)
        return [(txn.direction, txn.amount_fen, txn.account_id) for txn in txns]


def _deadline():
    return iso(clock.now().replace(hour=12, minute=30, second=0))


def _food_options(client, deadline=None):
    return client.post("/api/scene/food/options", json={
        "area_ref": "demo-office", "budget_fen": 4000, "deliver_before": deadline or _deadline(),
    })


def _grant(client, module, item_ref, allow=True):
    address = _payload(client.get("/api/scene/profile-refs", params={"kind": "address"}))["items"][0]["ref"]
    result = _payload(client.post("/api/scene/disclosures", json={
        "recipient": module, "purpose": "delivery", "fields": ["address"], "subject_ref": address,
        "context_ref": item_ref, "allow": allow, "request_id": uuid4().hex,
    }))
    if allow:  # 许可 30 分钟，前端按剩余秒数判断是否还能复用
        assert 0 < result["expires_in_s"] <= 1800
    return address, result.get("grant_ref")


def _food_quote(client, address, grant, item="F11"):
    return client.post("/api/scene/food/quotes", json={
        "item_ref": item, "spec": "standard", "quantity": 1, "address_ref": address, "grant_ref": grant,
        "deliver_before": _deadline(), "budget_fen": 4000,
    })


def _shop_quote(client, sku, size, address, grant):
    return client.post("/api/scene/shop/quotes", json={
        "sku": sku, "size": size, "quantity": 1, "address_ref": address, "grant_ref": grant,
    })


def _proposal(client, session_id, quote, request_id=None):
    params = {"operation": quote["operation"], "ref": quote["quote_ref"]}
    body = params | {"ref_version": quote["version"], "session_id": session_id,
                     "request_id": request_id or uuid4().hex}
    if quote.get("grant_ref"):
        body |= {"grant_ref": quote["grant_ref"], "source_ref": "debit"}
    return client.post("/api/scene/proposals", json=body)


def _session(client):
    return say(client, "你好")["session_id"]


def _orders(client, domain):
    return _payload(client.get("/api/scene/orders", params={"domain": domain}))["items"]


def _order(client, order_id):
    return _payload(client.get(f"/api/scene/orders/{order_id}"))


def _cancel_quote(client, order_id):
    return _payload(client.post(f"/api/scene/orders/{order_id}/cancel-quote", json={}))


def test_chat_returns_latest_purchase_in_requested_domain(client):
    sid = _session(client)
    quotes = [_food_quote(client, *_grant(client, "food", "F11")),
              _shop_quote(client, "S303", "39", *_grant(client, "shop", "S303"))]
    cards = []
    for quote in quotes:
        proposal = _payload(_proposal(client, sid, _payload(quote)))
        cards.append(_payload(confirm(client, proposal["card"]))["extra_cards"])
    assert say(client, "查原单", sid)["cards"] == cards[1]
    assert say(client, "查一下我的午餐单", sid)["cards"] == cards[0]
    assert say(client, "刚才的网购订单", sid)["cards"] == cards[1]


def test_lunch_comparison_uses_inclusive_fees_and_deadline_without_debit(client):
    before = _debit()
    options = _payload(_food_options(client))
    assert [(item["name"], item["total_fen"], item["eta_window"]["end_at"][11:16])
            for item in options["eligible"]] == [("鸡肉饭", 3600, "12:26"), ("蔬菜饭", 3200, "12:29")]
    late, = options["excluded"]
    assert late["name"] == "面套餐" and late["total_fen"] == 3200
    assert late["eta_window"]["end_at"][11:16] == "12:35"
    assert late["reasons"][0]["code"] == "DELIVERY_TOO_LATE"
    earlier = iso(clock.now().replace(hour=12, minute=27))
    assert [item["item_ref"] for item in _payload(_food_options(client, earlier))["eligible"]] == ["F11"]
    assert _debit() == before


def test_food_requires_permission_and_revalidates_stock_price_and_delivery(client, monkeypatch):
    before = _debit()
    address, refused = _grant(client, "food", "F11", allow=False)
    assert refused is None
    refused_quote = _food_quote(client, address, "withheld")
    assert refused_quote.status_code == 409
    assert refused_quote.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"
    address, grant = _grant(client, "food", "F11")
    wrong_scope = _food_quote(client, address, grant, "F12")
    assert wrong_scope.status_code == 409
    assert wrong_scope.json()["detail"]["code"] == "DISCLOSURE_SCOPE_CHANGED"
    quote = _payload(_food_quote(client, address, grant))
    proposal = _payload(_proposal(client, _session(client), quote))
    auth = _payload(confirm_only(client, proposal["card"]))
    assert auth["status"] == "awaiting_auth"
    meal = commerce.MEALS["F11"]
    monkeypatch.setitem(commerce.MEALS, "F11", replace(meal, stock=0))
    assert _food_quote(client, address, grant).json()["detail"]["code"] == "OUT_OF_STOCK"
    assert _proposal(client, _session(client), quote).status_code == 409
    challenge = auth["card"]
    verified = _payload(client.post(f"/api/auth/challenges/{challenge['challenge_id']}/verify", json={
        "factor": "face", "value": f"face-ok:{challenge['digest']}",
    }))
    assert verified["status"] in ("invalidated", "failed")
    monkeypatch.setitem(commerce.MEALS, "F11", replace(meal, unit_fen=3400))
    assert _proposal(client, _session(client), quote).status_code == 409
    monkeypatch.setitem(commerce.MEALS, "F11", replace(meal, eta_min=(28, 32)))
    assert _food_quote(client, address, grant).json()["detail"]["code"] == "DELIVERY_TOO_LATE"
    assert _debit() == before


def test_food_paid_once_and_late_provider_events_cannot_cancel_preparation(client):
    debit_id, initial_balance, last_transaction = _debit()
    address, grant = _grant(client, "food", "F11")
    quote = _payload(_food_quote(client, address, grant))
    request_id = uuid4().hex
    session_id = _session(client)
    proposal = _payload(_proposal(client, session_id, quote, request_id))
    assert _payload(_proposal(client, session_id, quote, request_id))["action_id"] == proposal["action_id"]
    assert _payload(confirm(client, proposal["card"]))["status"] == "succeeded"
    confirm_only(client, proposal["card"])
    listed, = _orders(client, "food")
    order = _order(client, listed["order_id"])
    assert (order["bank_state"], order["provider_state"], order["amount_fen"]) == ("paid", "accepted", 3600)
    assert _debit()[1] == initial_balance - 3600

    provider_ref = order["provider_order_ref"]
    preparing = f"{provider_ref}:preparing:2"
    delivering = f"{provider_ref}:delivering:3"
    delivered = f"{provider_ref}:delivered:4"
    clock.travel(timedelta(minutes=10))
    with new_session() as db:
        commerce.tick(db, _uid())
        row = get_order(db, _uid(), order["order_id"])
        assert (row.data["provider_state"], row.data["provider_event_version"]) == ("preparing", 2)
        assert row.data["provider_event_ids"] == [preparing]
        assert row.data["as_of"] == iso()
        before_replay = row.data.copy()
        commerce.tick(db, _uid())
        assert row.data == before_replay
        db.commit()
    assert not _cancel_quote(client, order["order_id"])["cancellable"]
    assert _order(client, order["order_id"])["provider_state"] == "preparing"
    clock.travel(timedelta(minutes=7))
    with new_session() as db:
        commerce.tick(db, _uid())
        row = get_order(db, _uid(), order["order_id"])
        assert (row.data["provider_state"], row.data["provider_event_version"]) == ("delivering", 3)
        assert row.data["provider_event_ids"] == [preparing, delivering]
        before_replay = row.data.copy()
        notify = commerce.reconcile_provider_event
        assert notify(db, _uid(), provider_ref, delivering, 4) == {}
        assert notify(db, _uid(), provider_ref, f"{provider_ref}:accepted:1", 1) == {}
        assert row.data == before_replay
        db.commit()
    assert _order(client, order["order_id"])["provider_state"] == "delivering"
    clock.travel(timedelta(minutes=10))
    assert _order(client, order["order_id"])["provider_state"] == "delivered"
    with new_session() as db:
        row = get_order(db, _uid(), order["order_id"])
        assert row.data["provider_event_ids"] == [preparing, delivering, delivered]
        assert row.data["provider_event_version"] == 4
        before_replay = row.data.copy()
        commerce.tick(db, _uid())
        assert row.data == before_replay
    assert _new_ledger_rows(last_transaction) == [("out", 3600, debit_id)]


def test_shop_only_needs_shop_and_switching_sku_replaces_old_action(client):
    debit_id, _, last_transaction = _debit()
    for connection in _payload(client.get("/api/mcp/connections"))["items"]:
        if connection["module"] != "shop":
            _payload(client.put(f"/api/mcp/connections/{connection['module']}", json={
                "connected": False, "expected_version": connection["version"],
            }))
    items = _payload(client.get("/api/scene/shop/items", params={
        "category": "shoes", "max_fen": 35000, "preference": "日常步行",
    }))["items"]
    assert [(item["sku"], item["price_fen"]) for item in items] == [("S303", 26900), ("S301", 32900)]
    address, grant = _grant(client, "shop", "S303")
    first_quote = _payload(_shop_quote(client, "S303", "39", address, grant))
    session_id = _session(client)
    first = _payload(_proposal(client, session_id, first_quote))
    address, grant = _grant(client, "shop", "S301")
    second_quote = _payload(_shop_quote(client, "S301", 41, address, grant))
    assert first_quote["total_fen"] == 26900 and second_quote["total_fen"] == 32900
    assert second_quote["shipping_fen"] == 0 and second_quote["size"] == "41"
    second = _payload(_proposal(client, session_id, second_quote))
    assert first["digest"] != second["digest"]
    old_confirmation = confirm_only(client, first["card"])
    assert old_confirmation.status_code == 409 or _payload(old_confirmation)["status"] == "invalidated"
    assert _payload(confirm(client, second["card"]))["status"] == "succeeded"
    listed, = _orders(client, "shop")
    order = _order(client, listed["order_id"])
    assert (order["item"]["sku"], order["item"]["size"], order["item"]["quantity"]) == ("S301", "41", 1)
    with new_session() as db:
        details = get_order(db, _uid(), order["order_id"]).data["details"]
        assert (details["sku"], details["size"], details["quantity"]) == ("S301", "41", 1)
    assert order["bank_state"] == "paid" and order["amount_fen"] == 32900
    assert _new_ledger_rows(last_transaction) == [("out", 32900, debit_id)]


def test_shop_sold_out_changed_and_expired_quotes_require_a_new_quote(client, monkeypatch):
    before = _debit()
    address, grant = _grant(client, "shop", "S303")
    unavailable = _shop_quote(client, "S303", "42", address, grant)
    assert unavailable.status_code == 409 and unavailable.json()["detail"]["code"] == "OUT_OF_STOCK"
    quote = _payload(_shop_quote(client, "S303", "39", address, grant))
    # 剩余秒数按演示时钟算，前端靠它倒计时，不受浏览器日期影响
    assert 0 < quote["expires_in_s"] <= shops.QUOTE_TTL.total_seconds()
    item = next(item for item in shops.CATALOG if item.sku == "S303")
    with monkeypatch.context() as m:
        m.setattr(shops, "CATALOG", [replace(item, price_fen=27900) if entry is item else entry for entry in shops.CATALOG])
        assert _proposal(client, _session(client), quote).status_code == 409
    clock.travel(shops.QUOTE_TTL + timedelta(seconds=1))
    assert _proposal(client, _session(client), quote).status_code == 409
    assert _debit() == before


def test_shop_aftersale_is_based_on_original_order_and_refunds_the_original_source_once(client):
    debit_id, starting_balance, last_transaction = _debit()
    address, grant = _grant(client, "shop", "S303")
    session_id = _session(client)
    quote = _payload(_shop_quote(client, "S303", "39", address, grant))
    action = _payload(_proposal(client, session_id, quote))
    assert _payload(confirm(client, action["card"]))["status"] == "succeeded"
    listed, = _orders(client, "shop")
    original = _order(client, listed["order_id"])
    aftersale = _cancel_quote(client, original["order_id"])
    assert aftersale["cancellable"] and aftersale["refund_fen"] == 26900
    assert aftersale["original_source"] == original["source_ref"]
    request_id = uuid4().hex
    refund = _payload(_proposal(client, session_id, aftersale, request_id))
    assert _payload(_proposal(client, session_id, aftersale, request_id))["action_id"] == refund["action_id"]
    assert _payload(confirm(client, refund["card"]))["status"] == "succeeded"
    confirm_only(client, refund["card"])
    assert _debit()[1] == starting_balance - 26900
    refund_order, = [item for item in _orders(client, "shop") if item["order_id"] != original["order_id"]]
    order_id = refund_order["order_id"]
    refunded = _order(client, order_id)
    assert (refunded["bank_state"], refunded["parent_order_id"], refunded["refund_fen"]) == (
        "refunded", original["order_id"], 26900,
    )
    assert _order(client, order_id)["bank_state"] == "refunded"
    assert _order(client, original["order_id"])["bank_state"] == "refunded"
    assert not _cancel_quote(client, original["order_id"])["cancellable"]
    assert _debit()[1] == starting_balance
    assert _new_ledger_rows(last_transaction) == [("out", 26900, debit_id), ("in", 26900, debit_id)]


def test_food_cancellation_restores_stock_and_refund_without_restart(client):
    debit_id, starting_balance, last_transaction = _debit()
    address, grant = _grant(client, "food", "F11")
    session_id = _session(client)
    quote = _payload(_food_quote(client, address, grant))
    action = _payload(_proposal(client, session_id, quote))
    assert _payload(confirm(client, action["card"]))["status"] == "succeeded"
    original, = _orders(client, "food")
    aftersale = _cancel_quote(client, original["order_id"])
    assert aftersale["operation"] == "food.cancel" and aftersale["cancellable"]
    cancelled = _payload(_proposal(client, session_id, aftersale))
    assert _payload(confirm(client, cancelled["card"]))["status"] == "succeeded"
    assert _debit()[1] == starting_balance - 3600
    # 一次查原单就可完成对账，重复读取不能再退款或推进配送。
    clock.travel(timedelta(minutes=30))
    settled = _order(client, original["order_id"])
    assert (settled["provider_state"], settled["bank_state"]) == ("cancelled", "refunded")
    assert _order(client, original["order_id"])["provider_state"] == "cancelled"
    with new_session() as db:
        stock = db.get(commerce.CommerceStock, "food:F11:standard")
        assert (stock.available, stock.version) == (commerce.MEALS["F11"].stock, 3)
    assert _new_ledger_rows(last_transaction) == [("out", 3600, debit_id), ("in", 3600, debit_id)]


def test_shop_shipment_and_delivered_return_have_distinct_states(client):
    address, grant = _grant(client, "shop", "S301")
    session_id = _session(client)
    quote = _payload(_shop_quote(client, "S301", "41", address, grant))
    action = _payload(_proposal(client, session_id, quote))
    assert _payload(confirm(client, action["card"]))["status"] == "succeeded"
    original, = _orders(client, "shop")
    order_id = original["order_id"]
    clock.travel(timedelta(hours=1))
    assert _order(client, order_id)["provider_state"] == "pending_shipment"
    clock.travel(timedelta(hours=17))
    assert _order(client, order_id)["provider_state"] == "shipped"
    assert not _cancel_quote(client, order_id)["cancellable"]
    clock.travel(timedelta(hours=12))
    assert _order(client, order_id)["provider_state"] == "delivered"
    aftersale = _cancel_quote(client, order_id)
    assert aftersale["cancellable"] and aftersale["refund_fen"] == 32900
    action = _payload(_proposal(client, session_id, aftersale))
    assert _payload(confirm(client, action["card"]))["status"] == "succeeded"
    parent, child = sorted(_orders(client, "shop"), key=lambda item: item.get("parent_order_id") is not None)
    assert parent["provider_state"] == "return_accepted"
    assert (child["provider_state"], child["bank_state"]) == ("return_accepted", "refund_pending")
    final = _order(client, child["order_id"])
    assert (final["provider_state"], final["bank_state"]) == ("returned", "refunded")
