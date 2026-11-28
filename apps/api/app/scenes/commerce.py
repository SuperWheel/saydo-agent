"""本地外卖、商城与原单售后。银行扣款和退款由场景共用执行器负责。"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .. import clock
from ..core_mock import shops
from ..db import Base, get_db
from ..routes import current_user_id, require_entry
from .common import SceneOrder, check_grant, connection, fail, get_order, iso, issue_quote, load_quote, require_module

router = APIRouter(prefix="/api/scene", dependencies=[Depends(require_entry)])

_PURCHASES = {"food.buy", "shop.buy"}
_AFTERSALES = {"food.cancel", "shop.return"}


class CommerceStock(Base):
    __tablename__ = "scene_commerce_stock"

    stock_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    available: Mapped[int]
    version: Mapped[int]


@dataclass(frozen=True)
class Meal:
    store_ref: str
    store_name: str
    name: str
    unit_fen: int
    fees_fen: int
    eta_min: tuple[int, int]
    specs: tuple[str, ...] = ("standard",)
    stock: int = 10
    preferences: tuple[str, ...] = ()


MEALS = {
    "F11": Meal("FO01", "午间厨房", "鸡肉饭", 3200, 400, (20, 26), ("standard", "less_rice"),
                preferences=("鸡肉", "chicken")),
    "F12": Meal("FO02", "四季轻食", "蔬菜饭", 2800, 400, (23, 29),
                preferences=("清淡", "蔬菜", "素", "vegetarian")),
    "F13": Meal("FO03", "小巷面馆", "面套餐", 2700, 500, (28, 35), preferences=("面", "noodle")),
}
SHOE_STOCK = {
    "S301": {"38": 6, "39": 6, "40": 8, "41": 8, "42": 8, "43": 4, "44": 0},
    "S302": {"38": 4, "39": 4, "40": 4, "41": 4, "42": 4, "43": 2},
    "S303": {"36": 4, "37": 4, "38": 6, "39": 6, "40": 6, "41": 6, "42": 0, "43": 4},
}


def _local(at: datetime) -> datetime:
    return at.astimezone(clock.TZ).replace(tzinfo=None) if at.tzinfo else at


def _parse(value: str) -> datetime:
    return _local(datetime.fromisoformat(value))


def _window(start: datetime, end: datetime) -> dict:
    return {"start_at": iso(start), "end_at": iso(end)}


def _stock_key(module: str, item_ref: str, variant: str) -> str:
    return f"{module}:{item_ref}:{variant}"


def _read_stock(db: Session, key: str, default: int) -> tuple[int, int]:
    row = db.get(CommerceStock, key)
    return (row.available, row.version) if row else (default, 1)


def _change_stock(db: Session, details: dict, change: int) -> None:
    key = details["inventory_key"]
    locked_row = select(CommerceStock).where(CommerceStock.stock_key == key).with_for_update()
    row = db.scalar(locked_row.execution_options(populate_existing=True))
    if row is None:
        try:
            with db.begin_nested():
                row = CommerceStock(stock_key=key, available=details["initial_stock"], version=1)
                db.add(row)
                db.flush()
        except IntegrityError:
            row = db.scalar(locked_row)
            if row is None:
                raise
    if change < 0 and (row.available < -change or row.version != details["stock_version"]):
        fail(409, "STOCK_CHANGED", "库存已变化，请重新选择", ref=details["quote_ref"],
             current_version=row.version)
    row.available += change
    row.version += 1


def _meal_eta(meal: Meal, deadline: datetime, at: datetime, quantity: int) -> dict:
    # 夹具以午间首个配送批次开始，每五分钟一个新批次。固定时钟 12:00 可复演三份菜单。
    batch = at.replace(minute=at.minute // 5 * 5, second=0, microsecond=0)
    dispatch = max(batch, datetime.combine(deadline.date(), time(12)))
    start, end = (dispatch + timedelta(minutes=minutes + 2 * (quantity - 1)) for minutes in meal.eta_min)
    return _window(start, end)


def food_menu(db: Session, uid: int, area_ref: str, budget_fen: int, deliver_before: datetime,
              preferences: str | list | dict | None = None) -> dict:
    require_module(db, uid, "food")
    at, deadline = clock.now(), _local(deliver_before)
    eligible, excluded = [], []
    for item_ref, meal in MEALS.items():
        eta = _meal_eta(meal, deadline, at, 1)
        total = meal.unit_fen + meal.fees_fen
        inventory = [_read_stock(db, _stock_key("food", item_ref, spec), meal.stock) for spec in meal.specs]
        candidate = {"item_ref": item_ref, "store_ref": meal.store_ref, "store_name": meal.store_name,
                     "name": meal.name, "specs": list(meal.specs), "food_fen": meal.unit_fen,
                     "delivery_fen": meal.fees_fen, "total_fen": total, "eta_window": eta}
        reasons = []
        if not any(available > 0 for available, _ in inventory):
            reasons.append({"code": "OUT_OF_STOCK", "message": "餐品已售罄"})
        if total > budget_fen:
            reasons.append({"code": "OVER_BUDGET", "message": "含配送费价格超过预算"})
        if _parse(eta["end_at"]) > deadline:
            reasons.append({"code": "DELIVERY_TOO_LATE", "message": "最晚送达时间超过截止"})
        if reasons:
            excluded.append(candidate | {"reason": reasons[0]["message"], "reasons": reasons})
        else:
            eligible.append(candidate | {"reason": "在预算内且可按时送达"})
    preference = str(preferences or "").lower()
    earliest = min((item["eta_window"]["end_at"] for item in eligible), default=None)
    cheapest = min((item["total_fen"] for item in eligible), default=None)
    for candidate in eligible:
        meal = MEALS[candidate["item_ref"]]
        matched = any(value in preference for value in meal.preferences)
        if matched:
            candidate["reason"] = "符合口味偏好"
        elif candidate["eta_window"]["end_at"] == earliest:
            candidate["reason"] = "较早送达"
        elif candidate["total_fen"] == cheapest:
            candidate["reason"] = "含配送费价格较低"
    eligible.sort(key=lambda candidate: candidate["reason"] != "符合口味偏好")
    return {"eligible": eligible, "excluded": excluded, "area_ref": area_ref, "budget_fen": budget_fen,
            "deliver_before": iso(deadline)}


def _food_facts(db: Session, item_ref: str, spec: str, quantity: int, deadline: datetime,
                budget_fen: int | None = None) -> dict:
    meal = MEALS.get(item_ref)
    if meal is None:
        fail(409, "ITEM_UNAVAILABLE", "餐品已下架，请重新选择", ref=item_ref)
    if spec not in meal.specs:
        fail(409, "SPEC_UNAVAILABLE", "餐品规格不可选，请重新选择", ref=item_ref)
    key = _stock_key("food", item_ref, spec)
    available, stock_version = _read_stock(db, key, meal.stock)
    if available < quantity:
        fail(409, "OUT_OF_STOCK", "所选餐品规格库存不足，请重新选择", ref=item_ref,
             current_version=stock_version)
    eta = _meal_eta(meal, deadline, clock.now(), quantity)
    if _parse(eta["end_at"]) > deadline:
        fail(409, "DELIVERY_TOO_LATE", "所选餐品无法按时送达，请重新选择", ref=item_ref)
    base = meal.unit_fen * quantity
    total = base + meal.fees_fen
    if budget_fen is not None and total > budget_fen:
        fail(409, "OVER_BUDGET", "所选餐品含配送费超过预算，请重新选择", ref=item_ref)
    return {"provider_ref": meal.store_ref, "store_ref": meal.store_ref, "store_name": meal.store_name,
            "item_ref": item_ref, "item_name": meal.name, "spec": spec, "quantity": quantity,
            "base_fen": base, "fees_fen": meal.fees_fen, "total_fen": total, "delivery_window": eta,
            "stock_version": stock_version, "inventory_key": key, "initial_stock": meal.stock,
            "terms": "开始制作前可取消，退款退回原付款来源。"}


def _shipping_window(quote: shops.Quote) -> dict:
    if quote.shop.slot == shops.INSTANT:
        return _window(quote.quoted_at, quote.quoted_at)
    limits = (time(10), time(12))
    if quote.shop.id == "GR01":
        limits = (time(9), time(11))
    elif quote.shop.slot != "上午 10:00–12:00 送达":
        limits = (time(9), time(18))
    return _window(*(datetime.combine(quote.delivery_date, limit) for limit in limits))


def _shop_sizes(item: shops.Item) -> dict[str, int]:
    return SHOE_STOCK.get(item.sku, {"standard": 12})


def shop_options(db: Session, uid: int, category: str, max_fen: int | None = None,
                 preference: str | None = None) -> dict:
    require_module(db, uid, "shop")
    if category in ("鞋", "鞋服", "运动鞋", "步行鞋"):
        category = "shoes"
    if category not in shops.CATEGORY_LABELS:
        return {"items": []}
    quotes = shops.options(category, for_whom=preference or "", delivery_date=None, at=clock.now(),
                           n=len(shops.CATALOG))
    walks = category == "shoes" and any(word in (preference or "").lower()
                                        for word in ("walk", "步行", "走路", "健步", "通勤"))
    if walks:
        quotes.sort(key=lambda quote: ("健步" not in quote.item.name, quote.item.price_fen))
    items = []
    for quote in quotes:
        item = quote.item
        if max_fen is not None and item.price_fen > max_fen:
            continue
        sizes = []
        for size, default in _shop_sizes(item).items():
            available, version = _read_stock(db, _stock_key("shop", item.sku, size), default)
            sizes.append({"size": size, "available": available > 0, "stock": available, "stock_version": version})
        items.append({"sku": item.sku, "merchant_ref": quote.shop.id, "merchant_name": quote.shop.label,
                      "name": item.name, "price_fen": item.price_fen,
                      "attributes": {"category": category, "description": item.note}, "sizes": sizes,
                      "lead_days": item.lead_days, "delivery": quote.delivery,
                      "reason": "软底防滑，适合日常步行" if walks and "健步" in item.name else item.note})
    return {"items": items}


def _shop_facts(db: Session, sku: str, size: str, quantity: int) -> dict:
    quote = shops.quote_item(sku, delivery_date=None, at=clock.now())
    if quote is None:
        fail(409, "ITEM_UNAVAILABLE", "商品已下架，请重新选择", ref=sku)
    defaults = _shop_sizes(quote.item)
    if size not in defaults:
        fail(409, "SIZE_UNAVAILABLE", "所选尺码不可选，请重新选择", ref=sku)
    key = _stock_key("shop", sku, size)
    available, stock_version = _read_stock(db, key, defaults[size])
    if available < quantity:
        fail(409, "OUT_OF_STOCK", "所选尺码库存不足，请重新选择", ref=sku, current_version=stock_version)
    base = quote.item.price_fen * quantity
    return {"provider_ref": quote.shop.id, "merchant_ref": quote.shop.id, "merchant_name": quote.shop.label,
            "item_ref": sku, "item_name": quote.item.name, "sku": sku, "size": size, "quantity": quantity,
            "base_fen": base, "fees_fen": 0, "total_fen": base, "shipping_fen": 0,
            "stock_version": stock_version, "inventory_key": key, "initial_stock": defaults[size],
            "delivery_window": _shipping_window(quote), "instant": quote.shop.slot == shops.INSTANT,
            "terms": quote.shop.refund, "return_terms": quote.shop.refund}


def _delivery_grant(db: Session, uid: int, module: str, address_ref: str, grant_ref: str, item_ref: str) -> dict:
    fields = ["address"]
    check_grant(db, uid, grant_ref, module, "delivery", address_ref, item_ref, fields)
    return {"recipient": module, "purpose": "delivery", "subject_ref": address_ref, "context_ref": item_ref,
            "fields": fields}


def food_quote(db: Session, uid: int, item_ref: str, spec: str, quantity: int, address_ref: str, grant_ref: str,
               deliver_before: datetime, budget_fen: int | None = None) -> dict:
    require_module(db, uid, "food")
    grant = _delivery_grant(db, uid, "food", address_ref, grant_ref, item_ref)
    deadline = _local(deliver_before)
    facts = _food_facts(db, item_ref, spec, quantity, deadline, budget_fen)
    return issue_quote(db, uid, "food", "food.buy", facts | {
        "address_ref": address_ref, "grant_ref": grant_ref, "required_grants": [grant],
        "deliver_before": iso(deadline), "budget_fen": budget_fen,
    }, ttl_minutes=5)


def shop_quote(db: Session, uid: int, sku: str, size: str, quantity: int, address_ref: str, grant_ref: str) -> dict:
    require_module(db, uid, "shop")
    grant = _delivery_grant(db, uid, "shop", address_ref, grant_ref, sku)
    facts = _shop_facts(db, sku, size, quantity)
    return issue_quote(db, uid, "shop", "shop.buy", facts | {
        "address_ref": address_ref, "grant_ref": grant_ref, "required_grants": [grant],
    }, ttl_minutes=int(shops.QUOTE_TTL.total_seconds() / 60))


def _provider_state(order: SceneOrder, at: datetime) -> str:
    current = order.data["provider_state"]
    steps = order.data.get("fulfillment_steps", [])
    states = ["pending", "accepted", *(step["state"] for step in steps)]
    if current in states:
        for step in steps:
            if at >= _parse(step["at"]) and states.index(step["state"]) > states.index(current):
                current = step["state"]
    return current


def _delivered_at(order: SceneOrder) -> datetime:
    return _parse(next(step["at"] for step in order.data["fulfillment_steps"] if step["state"] == "delivered"))


def _shop_return_eligible(order: SceneOrder, state: str, at: datetime) -> tuple[bool, str]:
    details = order.data["details"]
    provider = details["provider_ref"]
    if provider in ("FL01", "CK01"):
        cutoff = _parse(details["delivery_window"]["start_at"]) - timedelta(hours=12 if provider == "FL01" else 24)
        return (state in ("accepted", "pending_shipment") and at < cutoff, "免费取消时限已过")
    if state in ("accepted", "pending_shipment"):
        return True, ""
    if state == "shipped" and provider == "GR01":
        return True, ""
    if state == "shipped":
        return False, "商品已发货，签收后可按原单条款申请退货"
    if state == "delivered":
        duration = timedelta(hours=24) if provider == "GR01" else timedelta(days=7)
        return at <= _delivered_at(order) + duration, "已超过原单售后时限"
    return False, "当前订单状态不可办理售后"


def _aftersale_facts(order: SceneOrder) -> dict:
    original = order.data
    details = original["details"]
    at = clock.now()
    state = _provider_state(order, at)
    available = max(0, original["amount_fen"] - (original.get("refund_fen") or 0))
    if original["bank_state"] != "paid" or available == 0:
        allowed, explanation = False, "当前原单没有可退余额或已有售后在处理"
    elif original["operation"] == "food.buy":
        allowed, explanation = state == "accepted", "开始制作后不可取消餐单"
    else:
        allowed, explanation = _shop_return_eligible(order, state, at)
    refund = available if allowed else 0
    return {"provider_ref": details["provider_ref"], "item_ref": details["item_ref"],
            "item_name": details["item_name"], "quantity": details["quantity"], "terms": details["terms"],
            "base_fen": refund, "fees_fen": 0, "total_fen": refund, "fee_fen": 0, "refund_fen": refund,
            "cancellable": allowed, "reason": None if allowed else explanation, "original_source": original["source_ref"],
            "original_provider_state": state, "parent_order_id": original["order_id"], "required_grants": []}


def _purchase_order(db: Session, uid: int, order_id: str) -> SceneOrder:
    order = get_order(db, uid, order_id)
    if order.data.get("operation") not in _PURCHASES:
        fail(404, "ORDER_NOT_FOUND", "未找到餐单或商城原单", ref=order_id)
    return order


def cancel_quote(db: Session, uid: int, order_id: str, reason: str | None = None) -> dict:
    order = _purchase_order(db, uid, order_id)
    module = order.data["domain"]
    require_module(db, uid, module)
    operation = "food.cancel" if module == "food" else "shop.return"
    label = order.data.get("source_label")
    if not label:  # 旧原单没有付款时的标签，按原账户补脱敏展示名。
        from ..models import Account, WishPot
        account = db.get(Account, order.data["account_ref"])
        if account and account.user_id == uid:
            if order.data["source_ref"] == "debit":
                label = f"本人借记卡 · {account.card_tail}"
            else:
                pot = db.scalar(select(WishPot).where(WishPot.user_id == uid, WishPot.account_id == account.id))
                label = "心愿罐 · " + pot.purpose if pot else "原心愿罐"
    return issue_quote(db, uid, module, operation, _aftersale_facts(order) |
                       {"requested_reason": reason, "original_source_label": label or "原付款账户"})


def resolve(db: Session, uid: int, operation: str, ref: str, version: int | None = None) -> dict:
    details = load_quote(db, uid, ref, version, operation)
    module = operation.split(".", 1)[0]
    if operation in _PURCHASES:
        _delivery_grant(db, uid, module, details["address_ref"], details["grant_ref"], details["item_ref"])
        if module == "food":
            current = _food_facts(db, details["item_ref"], details["spec"], details["quantity"],
                                  _parse(details["deliver_before"]), details["budget_fen"])
        else:
            current = _shop_facts(db, details["sku"], details["size"], details["quantity"])
            if current["instant"]:  # 电子卡承诺即时到账，重查时刻变化不改变承诺。
                current["delivery_window"] = details["delivery_window"]
        if any(details.get(key) != value for key, value in current.items()):
            fail(409, "QUOTE_CHANGED", "价格、库存、条款或送达承诺已变化，请重新报价", ref=ref)
        descriptor = ({"standard": "常规", "less_rice": "少饭"}[details["spec"]] if module == "food"
                      else f"{details['sku']} · {details['size']}")
        rows = [["餐品" if module == "food" else "商品", details["item_name"]], ["规格", descriptor],
                ["数量", str(details["quantity"])], ["最晚送达", details["delivery_window"]["end_at"]],
                ["售后条款", details["terms"]]]
        return details | {"direction": "out", "risk": "YELLOW", "business_key": ref,
                          "title": details["item_name"], "rows": rows}

    original = _purchase_order(db, uid, details["parent_order_id"])
    current = _aftersale_facts(original)
    if not current["cancellable"]:
        fail(409, "AFTERSALE_UNAVAILABLE", current["reason"], ref=details["parent_order_id"])
    if any(details.get(key) != value for key, value in current.items()):
        fail(409, "QUOTE_CHANGED", "原单状态或可退金额已变化，请重新查询售后", ref=ref)
    title = "取消外卖" if module == "food" else "商城售后"
    return details | {"direction": "in", "risk": "YELLOW", "business_key": details["parent_order_id"],
                      "title": f"{title} · {details['item_name']}",
                      "rows": [["原单", details["parent_order_id"]], ["商品", details["item_name"]],
                               ["退款去向", "原付款来源"], ["售后条款", details["terms"]]]}


def _fulfillment(module: str, details: dict, at: datetime) -> list[dict]:
    start, end = (_parse(details["delivery_window"][key]) for key in ("start_at", "end_at"))
    if module == "food":
        preparing = max(at + timedelta(minutes=3), start - timedelta(minutes=12))
        steps = [("preparing", preparing), ("delivering", max(preparing, start - timedelta(minutes=5))),
                 ("delivered", end)]
    elif details["instant"]:
        steps = [("delivered", at)]
    else:
        pending = at + timedelta(minutes=30)
        steps = [("pending_shipment", pending), ("shipped", max(pending, start - timedelta(hours=5))),
                 ("delivered", end)]
    return [{"state": state, "at": iso(when)} for state, when in steps]


def execute(db: Session, uid: int, operation: str, details: dict, order_id: str) -> dict:
    module = operation.split(".", 1)[0]
    provider_order_ref = f"{module}:{order_id}"
    if operation in _PURCHASES:
        _change_stock(db, details, -details["quantity"])
        fields = ("item_ref", "item_name", "spec", "quantity", "delivery_window") if module == "food" else (
            "item_ref", "item_name", "sku", "size", "quantity", "delivery_window",
        )
        return {"provider_state": "accepted", "provider_order_ref": provider_order_ref,
                "fulfillment_steps": _fulfillment(module, details, clock.now()),
                "item": {key: details[key] for key in fields}, "receipt_rows": details["rows"][:4]}

    parent = _purchase_order(db, uid, details["parent_order_id"])
    parent_details = parent.data["details"]
    current = _aftersale_facts(parent)
    if not current["cancellable"]:
        fail(409, "AFTERSALE_UNAVAILABLE", current["reason"], ref=details["parent_order_id"])
    if current["original_provider_state"] != details["original_provider_state"]:
        fail(409, "QUOTE_CHANGED", "原单状态已变化，请重新查询售后", ref=details["quote_ref"])
    state = current["original_provider_state"]
    cancelled = module == "food" or state in ("accepted", "pending_shipment", "shipped")
    if cancelled and state != "shipped":
        _change_stock(db, parent_details, parent_details["quantity"])
    provider_state = "cancelled" if cancelled else "return_accepted"
    parent.data = parent.data | {"provider_state": provider_state}
    return {"provider_state": provider_state, "provider_order_ref": provider_order_ref,
            "receipt_rows": [["原订单号", parent.id]]}


def reconcile(db: Session, uid: int, order: SceneOrder) -> dict:
    data = order.data
    if data["operation"] in _AFTERSALES and data["bank_state"] == "refund_pending":
        if data["provider_state"] == "return_accepted":
            parent = _purchase_order(db, uid, data["parent_order_id"])
            parent.data = parent.data | {"provider_state": "returned"}
            return {"refund_ready": True, "provider_state": "returned"}
        return {"refund_ready": True}
    if data["operation"] in _PURCHASES and data["bank_state"] == "paid":
        return _deliver_fulfillment_event(db, uid, order, clock.now())
    return {}


def reconcile_provider_event(db: Session, uid: int, provider_order_ref: str, event_id: str, version: int,
                             *, at: datetime | None = None) -> dict:
    """按原单应用模拟机构通知。同一事件或过时版本不会再推进状态。"""
    _, _, order_id = provider_order_ref.partition(":")
    order = _purchase_order(db, uid, order_id)
    if order.data.get("provider_order_ref") != provider_order_ref:
        fail(404, "ORDER_NOT_FOUND", "未找到对应的机构原单", ref=provider_order_ref)
    data = order.data
    seen = data.get("provider_event_ids", [])
    if event_id in seen or version <= data.get("provider_event_version", 0):
        return {}
    updates = {}
    if data["bank_state"] == "paid":
        observed_at = at or clock.now()
        state = _provider_state(order, observed_at)
        if state != data["provider_state"]:
            updates = {"provider_state": state}
            data = data | {"as_of": iso(observed_at)}
    order.data = data | updates | {"provider_event_ids": [*seen, event_id], "provider_event_version": version}
    return updates


def _deliver_fulfillment_event(db: Session, uid: int, order: SceneOrder, at: datetime) -> dict:
    # 接单是第 1 版。每次重读仍投递最新到期里程碑，旧事件由对账入口去重。
    steps = order.data.get("fulfillment_steps", [])
    for index in range(len(steps) - 1, -1, -1):
        step = steps[index]
        if at >= _parse(step["at"]):
            version = index + 2
            provider_ref = order.data["provider_order_ref"]
            event_id = f"{provider_ref}:{step['state']}:{version}"
            return reconcile_provider_event(db, uid, provider_ref, event_id, version, at=at)
    return {}


def tick(db: Session, uid: int) -> None:
    """用演示时钟投递已付款原单的模拟商家事件，由调用方提交事务。"""
    modules = [module for module in ("food", "shop") if connection(db, uid, module).connected]
    if not modules:
        return
    orders = db.scalars(select(SceneOrder).where(
        SceneOrder.user_id == uid,
        SceneOrder.data["domain"].as_string().in_(modules),
        SceneOrder.data["operation"].as_string().in_(_PURCHASES),
        SceneOrder.data["bank_state"].as_string() == "paid",
    ).with_for_update())
    at = clock.now()
    for order in orders:
        _deliver_fulfillment_event(db, uid, order, at)


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


_Ref = Annotated[str, Field(min_length=1, max_length=100)]
_Quantity = Annotated[StrictInt, Field(ge=1, le=99)]
_Fen = Annotated[StrictInt, Field(ge=0)]


class FoodOptionsIn(_Input):
    area_ref: _Ref
    budget_fen: _Fen
    deliver_before: AwareDatetime
    preferences: str | list | dict | None = None


class _DeliveryIn(_Input):
    address_ref: _Ref
    grant_ref: _Ref
    quantity: _Quantity


class FoodQuoteIn(_DeliveryIn):
    item_ref: _Ref
    spec: _Ref
    deliver_before: AwareDatetime
    budget_fen: _Fen | None = None


class ShopQuoteIn(_DeliveryIn):
    sku: _Ref
    size: _Ref | StrictInt = "standard"


class CancelQuoteIn(_Input):
    reason: str | None = Field(default=None, max_length=200)


def _public_quote(quote: dict) -> dict:
    return {key: value for key, value in quote.items() if key not in {"inventory_key", "initial_stock", "instant"}}


@router.post("/food/options")
def food_options_endpoint(body: FoodOptionsIn, db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    return food_menu(db, uid, **body.model_dump())


@router.post("/food/quotes")
def food_quote_endpoint(body: FoodQuoteIn, db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    quote = food_quote(db, uid, **body.model_dump())
    db.commit()
    return _public_quote(quote)


@router.get("/shop/items")
def shop_items_endpoint(category: str, max_fen: Annotated[int | None, Query(ge=0)] = None,
                        preference: str | None = None, db: Session = Depends(get_db),
                        uid: int = Depends(current_user_id)):
    return shop_options(db, uid, category, max_fen, preference)


@router.post("/shop/quotes")
def shop_quote_endpoint(body: ShopQuoteIn, db: Session = Depends(get_db), uid: int = Depends(current_user_id)):
    quote = shop_quote(db, uid, **(body.model_dump() | {"size": str(body.size)}))
    db.commit()
    return _public_quote(quote)


@router.post("/orders/{order_id}/cancel-quote")
def cancel_quote_endpoint(order_id: str, body: CancelQuoteIn | None = None, db: Session = Depends(get_db),
                          uid: int = Depends(current_user_id)):
    quote = cancel_quote(db, uid, order_id, body.reason if body else None)
    db.commit()
    return quote
