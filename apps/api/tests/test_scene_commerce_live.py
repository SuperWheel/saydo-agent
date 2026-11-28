"""从真实 FastAPI 对话入口走外卖、网购与银行授权。"""

from datetime import datetime, timedelta
from decimal import Decimal

from app import clock
from app.core_mock import shops

from .conftest import confirm_only, say
from .helpers import balance, ledger_ok
from .test_pots_card import deposit


def _ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def _pick(client, turn, item_ref):
    card, = turn["cards"]
    choice, = [option for option in card["options"] if option["selection"]["ref"] == item_ref]
    picked = say(client, "", turn["session_id"], selection=choice["selection"])
    assert picked["cards"][0]["selected_ref"] == item_ref


def _address_permission(client, recipient, context, *, allow=True):
    address, = _ok(client.get("/api/scene/profile-refs", params={"kind": "address"}))["items"]
    assert address["verified"] and address["masked_label"]
    disclosure = _ok(client.post("/api/scene/disclosures", json={
        "recipient": recipient, "purpose": "delivery", "fields": ["address"],
        "subject_ref": address["ref"], "context_ref": context, "allow": allow,
        "request_id": f"{recipient}-{context}-address-{allow}",
    }))
    assert disclosure["status"] == ("allowed" if allow else "withheld")
    assert ("grant_ref" in disclosure) == allow
    return {"address_ref": address["ref"], "grant_ref": disclosure.get("grant_ref", "withheld")}


def _propose(client, turn, quote, request_id, **source):
    fields = {"grant_ref": quote["grant_ref"]} if "grant_ref" in quote else {}
    return client.post("/api/scene/proposals", json={
        "operation": quote["operation"], "ref": quote["quote_ref"], "ref_version": quote["version"],
        "session_id": turn["session_id"], "request_id": request_id, **fields, **source,
    })


def _confirm(client, proposal):
    card = proposal["card"]
    assert card["type"] == "confirm" and card["level"] == "YELLOW"
    assert (card["action_id"], card["digest"]) == (proposal["action_id"], proposal["digest"])
    confirmed = _ok(confirm_only(client, card))
    assert confirmed["status"] == "awaiting_auth"
    auth = confirmed["card"]
    assert (auth["action_id"], auth["digest"]) == (card["action_id"], card["digest"])
    return auth


def _verify(client, auth):
    return client.post(f"/api/auth/challenges/{auth['challenge_id']}/verify", json={
        "factor": "face", "value": f"face-ok:{auth['digest']}",
    })


def _set_module(client, module, connected):
    items = _ok(client.get("/api/mcp/connections"))["items"]
    row, = [item for item in items if item["module"] == module]
    result = _ok(client.put(f"/api/mcp/connections/{module}", json={
        "connected": connected, "expected_version": row["version"],
    }))
    assert result["item"]["connected"] is connected


def _order_url(receipt):
    assert receipt["status"] == "succeeded", receipt
    return "/api/scene/orders/" + dict(receipt["card"]["rows"])["订单号"]


def test_lunch_chat_selection_and_paid_order_survive_food_disconnect(client):
    """A06–A07：手填最晚时间，点选准时餐，支付后断联再查原单。"""
    before = balance(client)
    _set_module(client, "calendar", False)
    first = say(client, "帮我点午餐外卖，预算40元")
    assert first["cards"][0]["scene"] == "food" and not first["cards"][0]["scene_data"]
    turn = say(client, "最晚12:30送达", first["session_id"])
    card, = turn["cards"]
    menu = card["scene_data"]
    assert turn["session_id"] == first["session_id"]
    assert {option["selection"]["ref"] for option in card["options"]} == {"F11", "F12"}
    assert [(item["total_fen"], item["eta_window"]["end_at"][11:16]) for item in menu["eligible"]] == [
        (3600, "12:26"), (3200, "12:29"),
    ]
    late, = menu["excluded"]
    assert (late["total_fen"], late["eta_window"]["end_at"][11:16]) == (3200, "12:35")
    assert late["reasons"][0]["code"] == "DELIVERY_TOO_LATE"
    assert balance(client) == before
    _pick(client, turn, "F11")

    body = {"item_ref": "F11", "spec": "less_rice", "quantity": 1,
            "deliver_before": menu["deliver_before"], "budget_fen": menu["budget_fen"]}
    withheld = _address_permission(client, "food", "F11", allow=False)
    blocked = client.post("/api/scene/food/quotes", json=body | withheld)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "DISCLOSURE_REQUIRED"
    address = _address_permission(client, "food", "F11")
    quote = _ok(client.post("/api/scene/food/quotes", json=body | address))
    proposal = _ok(_propose(client, turn, quote, "lunch-pay", source_ref="debit"))
    assert proposal["card"]["amount"] == "36.00"
    auth = _confirm(client, proposal)
    assert balance(client) == before
    url = _order_url(_ok(_verify(client, auth)))
    assert _verify(client, auth).status_code == 409
    paid = _ok(client.get(url))
    assert (paid["bank_state"], paid["provider_state"], paid["amount_fen"]) == ("paid", "accepted", 3600)
    assert (paid["item"]["spec"], paid["item"]["quantity"]) == ("less_rice", 1)

    _set_module(client, "food", False)
    clock.travel(timedelta(minutes=17))
    disconnected = _ok(client.get(url))
    assert disconnected["stale"] is True and disconnected["bank_state"] == "paid"
    assert disconnected["provider_state"] == "accepted"
    _set_module(client, "food", True)
    recovered = _ok(client.get(url))
    assert recovered["stale"] is False and recovered["provider_state"] == "delivering"
    assert recovered["receipt_ref"] == paid["receipt_ref"]
    assert Decimal(before.replace(",", "")) - Decimal(balance(client).replace(",", "")) == 36
    assert ledger_ok(client)


def test_shop_chat_switch_expired_selection_then_return_to_original_pot(client, monkeypatch):
    """A08–A09：仅关联网购，换款并拒绝旧报价，签收后按原单退还心愿罐。"""
    pot_id = deposit(client, amount_fen=50_000, purpose="网购步行鞋")
    pot_source = f"pot:{pot_id}"
    before = balance(client)
    for row in _ok(client.get("/api/mcp/connections"))["items"]:
        if row["module"] != "shop":
            _set_module(client, row["module"], False)

    turn = say(client, "帮我网购步行鞋，预算350元")
    card, = turn["cards"]
    assert card["scene"] == "shop"
    assert [(item["sku"], item["price_fen"]) for item in card["scene_data"]["items"]] == [
        ("S303", 26900), ("S301", 32900),
    ]
    _pick(client, turn, "S303")
    address = _address_permission(client, "shop", "S303")
    first = _ok(client.post("/api/scene/shop/quotes", json={
        "sku": "S303", "size": "39", "quantity": 1, **address,
    }))
    old = _ok(_propose(client, turn, first, "shoe-first", source_ref="debit"))
    assert old["card"]["amount"] == "269.00"

    _pick(client, turn, "S301")
    address = _address_permission(client, "shop", "S301")
    body = {"sku": "S301", "size": "41", "quantity": 1, **address}
    # 只缩短这次报价的有效期，让它先于独立的地址许可及银行核身过期。
    with monkeypatch.context() as short_quote:
        short_quote.setattr(shops, "QUOTE_TTL", timedelta(minutes=1))
        selected = _ok(client.post("/api/scene/shop/quotes", json=body))
    expires = datetime.fromisoformat(selected["expires_at"]).replace(tzinfo=None)
    clock.travel(expires - clock.now() - timedelta(seconds=1))
    proposal = _ok(_propose(client, turn, selected, "shoe-selected", source_ref="pot", pot_id=pot_id))
    assert dict(proposal["card"]["rows"])["规格"] == "S301 · 41"
    assert proposal["card"]["amount"] == "329.00" and proposal["digest"] != old["digest"]
    assert confirm_only(client, old["card"]).status_code == 409
    auth = _confirm(client, proposal)
    clock.travel(timedelta(seconds=2))
    assert _ok(_verify(client, auth))["status"] == "invalidated"
    assert _ok(client.get("/api/scene/orders", params={"domain": "shop"}))["items"] == []
    pot_url = f"/api/pots/{pot_id}/txns"
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 50000

    refreshed = _ok(client.post("/api/scene/shop/quotes", json=body))
    retry = _ok(_propose(client, turn, refreshed, "shoe-requote", source_ref="pot", pot_id=pot_id))
    url = _order_url(_ok(_verify(client, _confirm(client, retry))))
    order = _ok(client.get(url))
    assert (order["item"]["sku"], order["item"]["size"], order["amount_fen"], order["source_ref"]) == (
        "S301", "41", 32900, pot_source,
    )
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 17100
    assert balance(client) == before
    delivery = datetime.fromisoformat(order["item"]["delivery_window"]["end_at"]).replace(tzinfo=None)
    clock.travel(delivery - clock.now())
    assert _ok(client.get(url))["provider_state"] == "delivered"
    before_return = balance(client)
    aftersale = _ok(client.post(f"{url}/cancel-quote", json={"reason": "尺码不合"}))
    assert aftersale["cancellable"] and aftersale["original_source"] == pot_source
    assert (aftersale["refund_fen"], aftersale["fee_fen"]) == (32900, 0)
    action = _ok(_propose(client, turn, aftersale, "shoe-return"))
    refund_receipt = _ok(_verify(client, _confirm(client, action)))
    assert dict(refund_receipt["card"]["rows"])["银行状态"] == "退款处理中"
    refund_url = _order_url(refund_receipt)
    assert _ok(client.get(pot_url))["pot"]["balance_fen"] == 17100
    refunded = _ok(client.get(refund_url))
    assert (refunded["bank_state"], refunded["provider_state"], refunded["refund_fen"]) == ("refunded", "returned", 32900)
    assert refunded["parent_order_id"] == order["order_id"]
    assert _ok(client.get(url))["bank_state"] == "refunded"
    assert _ok(client.get(refund_url))["receipt_ref"] == refunded["receipt_ref"]
    pot = _ok(client.get(pot_url))
    assert pot["pot"]["balance_fen"] == 50000
    assert [(row["kind"], row["amount_fen"]) for row in pot["items"]] == [
        ("refund", 32900), ("pay", -32900), ("deposit", 50000),
    ]
    assert balance(client) == before_return and ledger_ok(client)
