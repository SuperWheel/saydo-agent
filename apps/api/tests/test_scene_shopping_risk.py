from uuid import uuid4

import pytest

from .conftest import say
from .test_scene_shared import disclosure, ok


@pytest.mark.parametrize(("sku", "category", "quantity", "level"), [
    ("S301", "shoes", 1, "YELLOW"),
    ("A801", "appliance", 1, "RED"),
    ("K701", "giftcard", 1, "RED"),
])
def test_checkout_risk_uses_server_catalog_and_amount(client, sku, category, quantity, level):
    items = ok(client.get("/api/scene/shop/items", params={"category": category}))["items"]
    item = next(entry for entry in items if entry["sku"] == sku)
    grant = ok(disclosure(client, "shop", sku))
    q = ok(client.post("/api/scene/shop/quotes", json={"sku": sku, "size": item["sizes"][0]["size"],
           "quantity": quantity, "address_ref": grant["subject_ref"], "grant_ref": grant["grant_ref"]}))
    proposed = ok(client.post("/api/scene/proposals", json={"operation": "shop.buy", "ref": q["quote_ref"],
        "ref_version": q["version"], "session_id": say(client, "你好")["session_id"], "request_id": uuid4().hex}))
    assert proposed["card"]["level"] == level
