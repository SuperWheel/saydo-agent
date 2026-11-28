"""本地铁航供应方。行程、意向和票证在银行受控执行的同一事务中更新。"""

from datetime import date as Date, datetime, time, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .. import clock
from ..db import Base, get_db
from ..models import User
from ..money import fmt_yuan
from ..routes import current_user_id, require_entry
from ..travel_schedule import (
    CITIES, LEGACY_SERVICES, LEGACY_VARIANTS, city_name, hub, legacy_route, legacy_service, scheduled_services,
)
from .common import check_grant, connection, fail, get_order, issue_quote, load_quote, lock_user, require_module

router = APIRouter(prefix="/api/scene/trips", dependencies=[Depends(require_entry)])
Uid = Annotated[int, Depends(current_user_id)]
Db = Annotated[Session, Depends(get_db)]
Ref = Annotated[str, Field(min_length=1, max_length=200)]
MAX_BUDGET_FEN = 10**9
Fen = Annotated[StrictInt, Field(ge=0, le=MAX_BUDGET_FEN)]
Mode = Literal["rail", "air"]


class Trip(Base):
    __tablename__ = "scene_trips"
    __table_args__ = (UniqueConstraint("user_id", "request_id"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    request_id: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.now)
    original_constraints: Mapped[dict] = mapped_column(JSON)
    constraints: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    # 票证和意向按本行程锁定。旧票、授权售后和已完成意向保留各自的历史引用。
    intents: Mapped[dict] = mapped_column(JSON, default=dict)
    alerts: Mapped[dict] = mapped_column(JSON, default=dict)
    tickets: Mapped[dict] = mapped_column(JSON, default=dict)
    order_ids: Mapped[list] = mapped_column(JSON, default=list)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Constraints(Body):
    from_place: Ref
    destination: Ref
    date: Date
    arrive_by: Ref
    budget_fen: Fen
    event_ref: Ref | None = None
    mode: Mode | None = None


class Create(Constraints):
    request_id: Ref


class Patch(Body):
    expected_version: Annotated[StrictInt, Field(ge=1)]
    from_place: Ref | None = None
    destination: Ref | None = None
    date: Date | None = None
    arrive_by: Ref | None = None
    budget_fen: Fen | None = None
    event_ref: Ref | None = None
    mode: Mode | None = None


    @model_validator(mode="before")
    @classmethod
    def unpack_constraints(cls, value):
        if isinstance(value, dict) and "constraints" in value:
            changes = value["constraints"]
            if not isinstance(changes, dict) or set(changes) - set(Constraints.model_fields):
                raise ValueError("行程修改字段无效")
            if set(value) - {"expected_version", "constraints"}:
                raise ValueError("请一次提交一组行程修改")
            return {"expected_version": value.get("expected_version"), **changes}
        return value


class QuoteIn(Body):
    offer_ref: Ref
    class_ref: Ref
    intent: Literal["buy", "hold", "waitlist", "presale", "withdraw", "balance"]
    passenger_ref: Ref | None = None
    grant_ref: Ref | None = None
    intent_id: Ref | None = None
    presale_order_ref: Ref | None = None


class AlertIn(Body):
    offer_ref: Ref
    kind: Literal["on_sale", "availability"]
    expires_at: datetime
    request_id: Ref


class AfterIn(Body):
    ticket_ref: Ref
    ticket_version: Annotated[StrictInt, Field(ge=1)] | None = None
    op: Literal["change", "refund"]
    new_offer_ref: Ref | None = None
    class_ref: Ref | None = None


def _id(prefix):
    return f"{prefix}_{uuid4().hex}"


def _iso(t):
    return t.replace(tzinfo=clock.TZ).isoformat(timespec="seconds")


def _instant(s):
    return datetime.fromisoformat(s).astimezone(clock.TZ).replace(tzinfo=None)


def _trip(db, uid, ref):
    trip = db.scalar(select(Trip).where(Trip.id == ref, Trip.user_id == uid).with_for_update())
    if not trip:
        fail(404, "TRIP_NOT_FOUND", "行程不存在")
    return trip


def _deadline(c):
    raw = c["arrive_by"]
    try:
        if "T" in raw or " " in raw:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None or dt.astimezone(clock.TZ).date().isoformat() != c["date"]:
                raise ValueError
            return dt.astimezone(clock.TZ).replace(tzinfo=None)
        return datetime.combine(Date.fromisoformat(c["date"]), time.fromisoformat(raw)).replace(tzinfo=None)
    except ValueError:
        fail(422, "INVALID_DEADLINE", "请填写行程当天的到会场截止时刻")


def _validate_constraints(db, uid, c):
    if not all(c.get(k) is not None for k in ("date", "arrive_by", "budget_fen", "from_place", "destination")):
        fail(422, "MISSING_CONSTRAINTS", "请补全行程日期、起终点、预算与截止时刻")
    if _deadline(c) <= clock.now():
        fail(422, "INVALID_DEADLINE", "行程截止时刻已经过去")
    origin, destination = city_name(c["from_place"]), city_name(c["destination"])
    if origin == destination:
        fail(422, "INVALID_ROUTE", "行程起终点相同")
    if origin not in CITIES or destination not in CITIES:
        fail(422, "INVALID_ROUTE", "支持的城市为" + "、".join(CITIES))
    if c.get("event_ref"):
        require_module(db, uid, "calendar")
        # 日历事件引用的归属通过共同的 D01 目录校验。
        from .calendar import check_event
        check_event(db, uid, c["event_ref"], purpose="trip")


def _basic(t):
    return {"trip_id": t.id, "version": t.version, "trip_version": t.version,
            "constraints": {"mode": None, **t.constraints}}


@router.post("")
def create_trip(body: Create, uid: Uid, db: Db):
    t = _create_trip(body, uid, db)
    db.commit()
    return _basic(t)


def _create_trip(body, uid, db):
    c = body.model_dump(mode="json", exclude={"request_id"})
    lock_user(db, uid)
    old = db.scalar(select(Trip).where(Trip.user_id == uid, Trip.request_id == body.request_id))
    if old:
        if {"mode": None, **old.original_constraints} != c:
            fail(409, "REQUEST_CONFLICT", "该请求号已经用于另一份行程")
        return old
    _validate_constraints(db, uid, c)
    t = Trip(id=_id("trip"), user_id=uid, request_id=body.request_id, original_constraints=c, constraints=c)
    db.add(t)
    db.flush()
    return t


@router.patch("/{trip_id}")
def edit_trip(trip_id: str, body: Patch, uid: Uid, db: Db):
    t = _edit_trip(trip_id, body, uid, db)
    db.commit()
    return _basic(t)


def _edit_trip(trip_id, body, uid, db):
    t = _trip(db, uid, trip_id)
    if t.version != body.expected_version:
        fail(409, "TRIP_VERSION_CHANGED", "请刷新行程后修改")
    previous = {"mode": None, **t.constraints}
    c = {**previous, **body.model_dump(mode="json", exclude_unset=True, exclude={"expected_version"})}
    _validate_constraints(db, uid, c)
    if c != previous:
        t.constraints = c
        t.version += 1
    return t


# 固定夹具同时含可购票、免费意向、订金及状态未知的原单。
# 开售／候补时刻相对于创建行程的时刻，可对同一日期复演快进。
_SERVICES = LEGACY_SERVICES


def _offers(t, mapped, constraints=None, *, legacy_only=False):
    c = constraints or t.constraints
    day = Date.fromisoformat(c["date"])
    now = clock.now()
    deadline = _deadline(c) if mapped else None
    origin, destination = c["from_place"], c["destination"]
    original_route = legacy_route(origin, destination)
    fixtures = []
    if original_route or legacy_only:
        fixtures.extend((legacy_service(mode, variant, origin, destination), True)
                        for mode in _SERVICES for variant in LEGACY_VARIANTS)
    if not legacy_only:
        fixtures.extend((service, False) for service in scheduled_services(day, origin, destination))
    for service, legacy in fixtures:
        mode, price, variant = service.mode, service.base_fen, service.variant
        if legacy:
            transfer_min, transfer_fen = _SERVICES[mode][-2:]
        else:
            _, transfer_min, transfer_fen = hub(mode, city_name(destination))
        departure, arrival = service.times(day)
        door = arrival + timedelta(minutes=transfer_min)
        source = "|".join([t.id, c["date"], origin, destination, mode, variant if legacy else service.service_no])
        ref = "offer_" + sha256(source.encode()).hexdigest()[:24]
        opens = t.created_at + timedelta(hours=2 if variant in {"standby", "paid_standby"} else 1)
        state = "available"
        if now >= departure:
            state = "departed"
        elif variant in {"presale", "unreleased"} and now < opens:
            state = "not_on_sale"
        elif variant in {"no_waitlist", "standby_timeout"} or (variant in {"standby", "paid_standby"} and now < opens):
            state = "sold_out"
        wait = variant in {"standby", "paid_standby", "standby_timeout"}
        charge = 5000 if variant in {"presale", "paid_standby"} else 0
        reason = "地图未关联，到会场时间与接驳费未知" if not mapped else ""
        if mapped and door > deadline:
            reason = "预计到会场时间超过截止"
        elif price + (transfer_fen if mapped else 0) > c["budget_fen"]:
            reason = "预计费用超出预算"
        eligible = (not reason if mapped else price <= c["budget_fen"]) and state != "departed"
        offer = {"offer_ref": ref, "provider_ref": f"travel.{mode}", "class_ref": f"{mode}.standard",
                 "class_label": service.class_label, "mode": mode, "service_no": service.service_no,
                 "variant": variant, "depart_at": _iso(departure), "arrive_at": _iso(arrival),
                 "station_refs": [service.departure_station, service.arrival_station],
                 "base_fen": price, "sale_state": state, "wait_supported": wait, "deposit_fen": charge,
                 "cancellation_loss_fen": 1000 if charge else 0, "eligible": eligible, "reason": reason,
                 "terms": "退票费18元，改签手续费10元。发车或起飞前30分钟截止退改。"}
        if state == "not_on_sale":
            offer["sale_at"] = _iso(opens)
        if mapped:
            offer.update(transfer_fen=transfer_fen, transfer_minutes=transfer_min, door_arrival=_iso(door),
                         estimated_total_fen=price+transfer_fen, on_time=door <= deadline)
        yield offer


def _offer(t, ref, cabin=None, *, constraints=None, mapped=False):
    for opt in _offers(t, mapped, constraints):
        if opt["offer_ref"] == ref and (cabin is None or opt["class_ref"] == cabin):
            return opt
    c = constraints or t.constraints
    if not legacy_route(c["from_place"], c["destination"]):
        # 旧版直建行程也可能保存旧夹具的票证、报价和意向引用。
        for opt in _offers(t, mapped, c, legacy_only=True):
            if opt["offer_ref"] == ref and (cabin is None or opt["class_ref"] == cabin):
                return opt
    fail(404, "OFFER_NOT_FOUND", "该行程没有此班次或席舱，请重新比选")


def _ticket(t, ref):
    ticket = t.tickets.get(ref)
    if not ticket:
        fail(404, "TICKET_NOT_FOUND", "原票不存在")
    return ticket


def _change_available(opt):
    return (opt["sale_state"] == "available"
            and clock.now() < _instant(opt["depart_at"]) - timedelta(minutes=30))


@router.get("/{trip_id}/options")
def options(trip_id: str, uid: Uid, db: Db, mode: Mode | None = None,
            ticket_ref: Ref | None = None):
    data = _options(trip_id, uid, db, mode, ticket_ref)
    db.commit()
    return data


def _options(trip_id, uid, db, mode=None, ticket_ref=None):
    t = _trip(db, uid, trip_id)
    require_module(db, uid, "travel")
    mapped = connection(db, uid, "map").connected
    ticket = _ticket(t, ticket_ref) if ticket_ref else None
    constraints = {"mode": None, **(ticket["constraints"] if ticket else t.constraints)}
    preference = ticket["mode"] if ticket else constraints["mode"]
    opts = [o for o in _offers(t, mapped, constraints)
            if (mode is None or o["mode"] == mode) and (preference is None or o["mode"] == preference)]
    if ticket:
        opts = [o for o in opts if o["offer_ref"] != ticket["offer_ref"] and _change_available(o)]
    opts.sort(key=lambda o: (o["variant"] != "standard", not o["eligible"], o["depart_at"]))
    return {**_basic(t), "constraints": constraints, "map_available": mapped, "options": opts}


def _save(t, collection, key, record):
    records = getattr(t, collection)
    if collection == "intents":
        previous = records.get(key)
        version = previous.get("version", 1) if previous else 1
        if previous and previous["state"] != record["state"]:
            version += 1
        record = {**record, "version": version}
    setattr(t, collection, {**records, key: {**record, "as_of": _iso(clock.now())}})


def _scan(t):
    now = clock.now()
    events = []
    for collection, identity in (("alerts", "alert_ref"), ("intents", "intent_id")):
        for ref, rec in getattr(t, collection).items():
            if rec["state"] not in {"watching", "waiting", "held", "presale", "ready"}:
                continue
            state = None
            if now >= _instant(rec["expires_at"]):
                state = "expired"
            elif rec["state"] in {"watching", "waiting", "presale"}:
                offer = _offer(t, rec["offer_ref"], constraints=rec["constraints"])
                if offer["sale_state"] == "available":
                    state = "notified" if collection == "alerts" else "ready"
            if state:
                _save(t, collection, ref, {**rec, "state": state})
                events.append({"type": "trip."+state, "trip_id": t.id, identity: ref,
                               "state": state, "offer_ref": rec["offer_ref"]})
    return events


def tick(db, uid):
    if not connection(db, uid, "travel").connected:
        return []
    events = []
    for t in db.scalars(select(Trip).where(Trip.user_id == uid).with_for_update()):
        events += _scan(t)
    return events


def _public_record(record):
    return {k: v for k, v in record.items() if k not in {"constraints", "payments", "grant_ref", "request_id"}}


def _offer_snapshot(opt):
    return {k: opt[k] for k in ("offer_ref", "class_ref", "class_label", "mode", "service_no", "provider_ref",
                                "base_fen", "depart_at", "arrive_at", "station_refs")}


def _public_intent(t, record):
    offer = record.get("offer") or _offer_snapshot(_offer(t, record["offer_ref"], constraints=record["constraints"]))
    return {**_public_record(record), "offer": offer}


def _ticket_no(ticket):
    suffix = ticket["ticket_ref"].removeprefix("ticket_")[:12].upper()
    return ticket.get("ticket_no") or f"{ticket['service_no']}-{suffix}"


@router.get("/{trip_id}")
def trip_view(trip_id: str, uid: Uid, db: Db):
    t = _trip(db, uid, trip_id)
    connected = connection(db, uid, "travel").connected
    if connected:
        _scan(t)
    tickets = [{**_public_record(v), "ticket_no": _ticket_no(v)} for v in t.tickets.values()]
    mapped = connected and connection(db, uid, "map").connected
    transfers = []
    if mapped:
        for ref, ticket in t.tickets.items():
            if ticket["state"] == "issued":
                opt = _offer(t, ticket["offer_ref"], constraints=ticket["constraints"], mapped=True)
                transfers.append({"ticket_ref": ref, "arrival_station": opt["station_refs"][-1],
                                  "door_arrival": opt["door_arrival"], "transfer_fen": opt["transfer_fen"]})
    fields = {"order_id", "operation", "provider_state", "bank_state", "receipt_ref", "amount_fen",
              "refund_fen", "parent_order_id", "provider_order_ref", "ticket_ref", "source_ref", "as_of"}
    orders = [{k: v for k, v in get_order(db, uid, oid).data.items() if k in fields} for oid in t.order_ids]
    as_of = _iso(clock.now())
    if not connected:
        # 断联后只能读已存记录，刷新页面不能向前推进供应方的数据时间。
        records = [*orders, *tickets, *t.intents.values(), *t.alerts.values()]
        as_of = max((r["as_of"] for r in records if r.get("as_of")), default=_iso(t.created_at))
    db.commit()
    return {**_basic(t), "as_of": as_of, "intents": [_public_intent(t, i) for i in t.intents.values()],
            "alerts": [_public_record(a) for a in t.alerts.values()], "orders": orders, "tickets": tickets,
            "transfers": transfers, "stale": not connected}


@router.post("/{trip_id}/alerts")
def watch(trip_id: str, body: AlertIn, uid: Uid, db: Db):
    t = _trip(db, uid, trip_id)
    require_module(db, uid, "travel")
    _scan(t)
    if body.expires_at.tzinfo is None:
        fail(422, "INVALID_DEADLINE", "提醒截止时间须含时区")
    until = _iso(body.expires_at.astimezone(clock.TZ))
    for a in t.alerts.values():
        same = (body.offer_ref, body.kind, until) == (a["offer_ref"], a["kind"], a["expires_at"])
        if a["request_id"] == body.request_id and not same:
            fail(409, "REQUEST_CONFLICT", "请求号已用于其他提醒")
        if a["request_id"] == body.request_id or (same and a["state"] == "watching"):
            db.commit()
            return _public_record(a)
    opt = _offer(t, body.offer_ref)
    if _instant(until) <= clock.now() or _instant(until) > _instant(opt["depart_at"]):
        fail(422, "INVALID_DEADLINE", "提醒截止须在现在之后、出发之前")
    if opt["sale_state"] != ("not_on_sale" if body.kind == "on_sale" else "sold_out"):
        fail(409, "ALERT_UNAVAILABLE", "该班次当前无需此类提醒")
    ref = _id("alert")
    a = {"alert_ref": ref, "request_id": body.request_id, "offer_ref": body.offer_ref,
         "kind": body.kind, "state": "watching", "expires_at": until, "constraints": t.constraints,
         "trip_version": t.version}
    _save(t, "alerts", ref, a)
    db.commit()
    return _public_record(a)


@router.delete("/{trip_id}/alerts/{alert_ref}")
def unwatch(trip_id: str, alert_ref: str, uid: Uid, db: Db):
    t = _trip(db, uid, trip_id)
    a = t.alerts.get(alert_ref)
    if not a:
        fail(404, "ALERT_NOT_FOUND", "提醒不存在")
    updated = {**a, "state": "withdrawn"}
    _save(t, "alerts", alert_ref, updated)
    db.commit()
    return _public_record(updated)


_OPERATIONS = {"buy": "trip.buy", "hold": "trip.hold", "waitlist": "trip.waitlist", "presale": "trip.deposit",
               "withdraw": "trip.withdraw", "balance": "trip.balance"}
_LABELS = {"buy": "实名购票", "hold": "限时预留", "waitlist": "机构候补", "presale": "预售订金",
           "withdraw": "撤回机构意向", "balance": "预售尾款出票"}


def _permission(db, uid, trip_id, passenger, grant):
    if not passenger or not grant:
        fail(403, "DISCLOSURE_REQUIRED", "办理前请选择乘客并确认向出行平台披露身份")
    check_grant(db, uid, grant, "travel", "ticketing", passenger, trip_id, ["identity"])


def _parent_intent(t, request):
    intent = request["intent"]
    if intent == "withdraw":
        parent = t.intents.get(request.get("intent_id"))
    elif intent == "balance":
        parent = next((i for i in t.intents.values() if i["order_id"] == request.get("presale_order_ref")
                       and i.get("paid_fen", 0) > 0), None)
    else:
        return None
    if not parent or parent["offer_ref"] != request["offer_ref"]:
        fail(404, "INTENT_NOT_FOUND", "此行程没有匹配的机构意向或预订单")
    return parent


def _purchase_details(db, uid, t, req):
    intent = req["intent"]
    needs_identity = intent in {"buy", "presale", "balance", "waitlist"}
    if not needs_identity:
        req = {k: v for k, v in req.items() if k not in {"passenger_ref", "grant_ref"}}
    passenger_ref = req.get("passenger_ref")
    parent = _parent_intent(t, req)
    constraints = parent["constraints"] if parent else t.constraints
    opt = _offer(t, req["offer_ref"], req["class_ref"], constraints=constraints)
    state = opt["sale_state"]
    if state == "not_on_sale" and intent != "withdraw" and not (intent == "presale" and opt["variant"] == "presale"):
        fail(409, "NOT_ON_SALE", "班次尚未开售", sale_at=opt["sale_at"])
    if needs_identity:
        _permission(db, uid, t.id, passenger_ref, req.get("grant_ref"))
        if intent == "balance" and parent["passenger_ref"] != passenger_ref:
            fail(409, "PASSENGER_CHANGED", "乘客与原预订单不符")
    if intent != "withdraw" and state == "departed":
        fail(409, "DEPARTED", "班次已经出发")
    if intent in {"buy", "balance", "hold"} and state != "available":
        fail(409, "NO_AVAILABILITY", "该席舱当前没有余位")
    if intent == "waitlist" and (not opt["wait_supported"] or state != "sold_out"):
        fail(409, "WAITLIST_UNAVAILABLE", "该班次当前不接受候补，可查看余位提醒")
    if intent == "presale" and not (opt["variant"] == "presale" and state == "not_on_sale"):
        fail(409, "PRESALE_UNAVAILABLE", "该班次当前不接受订金预售")
    if intent == "withdraw":
        if parent["state"] not in {"waiting", "held", "presale", "ready", "expired"}:
            fail(409, "INTENT_CLOSED", "该意向已结束")
        if parent["state"] == "expired" and not parent["paid_fen"]:
            fail(409, "INTENT_EXPIRED", "免费意向已过期释放")
    if intent == "balance" and parent["state"] != "ready":
        fail(409, "BALANCE_UNAVAILABLE", "请先核对原预订单是否已兑现、是否仍有效")
    if intent != "withdraw":
        for ticket in t.tickets.values():
            if ticket["state"] == "issued" and ticket["passenger_ref"] == passenger_ref:
                fail(409, "ALREADY_TICKETED", "此行程已有该乘客的有效票证")
        for i in t.intents.values():
            if i.get("passenger_ref") != passenger_ref and not (intent == i["kind"] == "hold"):
                continue
            if i["state"] == "issuing":
                fail(409, "ISSUANCE_PENDING", "已扣款，正在查询原单出票结果")
            if parent or i["offer_ref"] != opt["offer_ref"]:
                continue
            if i["paid_fen"] and i["state"] == "expired":
                fail(409, "DEPOSIT_UNSETTLED", "该班次的有款意向已过期，请先按原单条款办理撤回",
                     ref=i["order_id"])
            if i["paid_fen"] and i["state"] == "withdrawn":
                refundable = max(0, i["paid_fen"] - i["cancellation_loss_fen"])
                original = get_order(db, uid, i["order_id"])
                if original.data.get("refund_fen", 0) < refundable:
                    fail(409, "REFUND_PENDING", "原意向退款尚未到账，请先查询原单", ref=i["order_id"])
            if i["state"] in {"waiting", "held", "presale", "ready"} and (i["paid_fen"] or i["kind"] == intent):
                fail(409, "INTENT_EXISTS", "已有该班次的有效意向，请查原单继续办理")
    paid = parent["paid_fen"] if parent else 0
    deposit = opt["deposit_fen"] if intent in {"presale", "waitlist"} else 0
    loss = parent["cancellation_loss_fen"] if intent == "withdraw" else (opt["cancellation_loss_fen"] if deposit else 0)
    amount = {"buy": opt["base_fen"], "hold": 0, "waitlist": deposit, "presale": deposit,
              "balance": opt["base_fen"]-paid, "withdraw": max(0, paid-loss)}[intent]
    direction = ("in" if intent == "withdraw" else "out") if amount else "none"
    cutoff = min(clock.now()+timedelta(minutes=30 if intent == "hold" else 240), _instant(opt["depart_at"]))
    title = f"{_LABELS[intent]} {opt['service_no']} {opt['class_label']}"
    terms = opt["terms"]
    if intent in {"hold", "presale", "waitlist", "withdraw"}:
        terms = (f"取消损失{loss/100:.2f}元，已付款按原来源退回扣除损失后的余额。" if deposit or paid
                 else "免费，可无损撤回。候补不保证席位。")
    # 同一业务重发重报价共用 key，完成撤回或退票后可办理下一代意向。
    completed = sum(i["state"] in {"withdrawn", "expired", "fulfilled", "closed"} for i in t.intents.values()
                    if i["offer_ref"] == opt["offer_ref"] and i.get("passenger_ref") == passenger_ref)
    completed += sum(ticket["passenger_ref"] == passenger_ref for ticket in t.tickets.values())
    key = "|".join([t.id, passenger_ref or "", intent, opt["offer_ref"], str(completed),
                    parent["intent_id"] if parent else ""])
    result = {**req, "operation": _OPERATIONS[intent], "trip_id": t.id, "trip_version": t.version,
              "title": title, "provider_ref": opt["provider_ref"], "item_ref": opt["offer_ref"],
              "service_no": opt["service_no"], "class_label": opt["class_label"], "mode": opt["mode"],
              "quantity": 1, "base_fen": amount, "fees_fen": 0, "total_fen": amount, "fare_fen": opt["base_fen"],
              "deposit_fen": paid or deposit, "balance_due_fen": opt["base_fen"]-paid-deposit,
              "hold_until": _iso(cutoff), "cancellation_loss_fen": loss, "wait_supported": opt["wait_supported"],
              "terms": terms, "required_grants": ["identity"] if needs_identity else [],
              "business_key": key, "direction": direction,
              "risk": "RED" if intent in {"buy","balance","presale"} or amount or loss else "YELLOW"}
    if parent:
        result["parent_order_id"] = parent["order_id"]
        result["parent_intent_version"] = parent.get("version", 1)
    if intent == "withdraw":
        result["refund_fen"] = amount
    # 两个供应方可并行候补；同一乘客的购票选择则互斥。
    result["intent_key"] = f"{t.id}|{req['passenger_ref']}|buy" if intent in {"buy", "balance"} else key
    result["rows"] = [["班次／席舱", opt["service_no"]+" "+opt["class_label"]], ["出发时间", opt["depart_at"]],
                      ["票面金额", fmt_yuan(opt["base_fen"])+" 元"]]
    if needs_identity:
        result["rows"].insert(0, ["乘客", db.get(User, uid).name[:1] + "*"])
    if intent in {"waitlist", "presale", "hold"}:
        result["rows"] += [["截止时间", result["hold_until"]], ["取消损失", fmt_yuan(loss)+" 元"]]
    if intent == "balance":
        result["rows"] += [["原预订单", parent["order_id"]], ["已付订金", fmt_yuan(paid)+" 元"]]
    if intent == "withdraw":
        result["rows"] += [["原意向", parent["intent_id"]], ["原路退款", fmt_yuan(amount)+" 元"]]
    return result


@router.post("/{trip_id}/quotes")
def quote_trip(trip_id: str, body: QuoteIn, uid: Uid, db: Db):
    t = _trip(db, uid, trip_id)
    require_module(db, uid, "travel")
    _scan(t)
    req = body.model_dump(exclude_none=True)
    if body.intent not in {"balance","withdraw"}:
        opt = _offer(t, body.offer_ref, body.class_ref)
        if opt["sale_state"] == "not_on_sale" and not (body.intent == "presale" and opt["variant"] == "presale"):
            db.commit()
            return {"trip_id": t.id, "offer_ref": body.offer_ref, "sale_state": "not_on_sale", "sale_at": opt["sale_at"]}
    d = _purchase_details(db, uid, t, req)
    result = issue_quote(db, uid, "travel", _OPERATIONS[body.intent], d)
    db.commit()
    return result


def _refund_parts(payments, amount):
    parts = []
    for payment in reversed(payments):
        portion = min(amount, payment["amount_fen"])
        if portion > 0:
            parts.append({"order_id": payment["order_id"], "amount_fen": portion})
            amount -= portion
    if amount:
        fail(409, "REFUND_LIMIT", "退款金额超过原票已付可退金额")
    return parts


def _aftersale_details(t, body):
    ticket = _ticket(t, body["ticket_ref"])
    if body.get("ticket_version", ticket["version"]) != ticket["version"]:
        fail(409, "TICKET_VERSION_CHANGED", "原票状态已更新，请刷新行程", current_version=ticket["version"])
    if ticket["state"] != "issued":
        fail(409, "TICKET_CLOSED", "原票已退、已改或已使用")
    now = clock.now()
    dep = _instant(ticket["depart_at"])
    cutoff = dep - timedelta(minutes=30)
    if now >= dep:
        fail(409, "TICKET_USED", "班次已出发，票证已使用")
    if now >= cutoff:
        fail(409, "AFTERSALE_WINDOW_CLOSED", "已过退改办理截止时间")
    op = body["op"]
    old = ticket["fare_fen"]
    new = 0
    fee = 1800 if op == "refund" else 1000
    opt = None
    if op == "change":
        if not body.get("new_offer_ref") or not body.get("class_ref"):
            fail(422, "NEW_OFFER_REQUIRED", "改签须选择新班次和席舱")
        opt = _offer(t, body["new_offer_ref"], body["class_ref"], constraints=ticket["constraints"])
        if opt["provider_ref"] != ticket["provider_ref"] or opt["offer_ref"] == ticket["offer_ref"]:
            fail(409, "INVALID_CHANGE", "请选择原票务机构的其他班次")
        if not _change_available(opt):
            fail(409, "CHANGE_UNAVAILABLE", "新班次没有可改席位或已过截止时间")
        new = opt["base_fen"]
    delta = new-old+fee
    refund = max(-delta, 0)
    additional = max(delta, 0)
    expires = _iso(min(cutoff, now + timedelta(minutes=10)))
    direction = "in" if refund else "out" if additional else "none"
    parts = _refund_parts(ticket["payments"], refund)
    return {**body, "trip_id": t.id, "trip_version": t.version, "ticket_version": ticket["version"],
            "operation": "trip."+op, "provider_ref": ticket["provider_ref"], "item_ref": ticket["ticket_ref"],
            "quantity": 1, "old_fen": old, "new_fen": new, "fee_fen": fee,
            "base_fen": abs(delta), "fees_fen": 0, "total_fen": abs(delta),
            "additional_fen": additional, "refund_fen": refund, "refund_parts": parts,
            "effective_until": expires, "expires_at": expires, "deadline": _iso(cutoff),
            "title": ("原票退票 " if op == "refund" else "原票改签 ") + ticket["service_no"],
            "terms": "退改成功后原票失效。退款按原支付来源逐笔处理。", "required_grants": [],
            "rows": [["原票", ticket["ticket_ref"]], ["原班次", ticket["service_no"]],
                     ["原票面", fmt_yuan(old)+" 元"], ["手续费", fmt_yuan(fee)+" 元"],
                     ["新班次", opt["service_no"] if opt else "—"], ["新票面", fmt_yuan(new)+" 元"],
                     ["本次补款", fmt_yuan(additional)+" 元"], ["原路退款", fmt_yuan(refund)+" 元"]],
            "risk": "RED", "direction": direction, "parent_order_id": ticket["order_id"],
            "business_key": f"{t.id}|{ticket['ticket_ref']}|{ticket['version']}|{op}"}


@router.post("/{trip_id}/aftersale-quotes")
def quote_aftersale(trip_id: str, body: AfterIn, uid: Uid, db: Db):
    t = _trip(db, uid, trip_id)
    require_module(db, uid, "travel")
    d = _aftersale_details(t, body.model_dump(exclude_none=True))
    q = issue_quote(db, uid, "travel", d["operation"], d)
    db.commit()
    return q


def resolve(db, uid, operation, ref, version=None):
    q = load_quote(db, uid, ref, version, operation)
    t = _trip(db, uid, q["trip_id"])
    _scan(t)
    if t.version != q["trip_version"]:
        fail(409, "TRIP_VERSION_CHANGED", "行程约束已变更，请重新核价")
    if operation in {"trip.refund", "trip.change"}:
        current = _aftersale_details(t, q)
    else:
        current = _purchase_details(db, uid, t, q)
    for k in ("risk", "direction", "total_fen", "business_key", "intent_key", "parent_intent_version",
              "ticket_version", "refund_parts"):
        if q.get(k) != current.get(k):
            fail(409, "QUOTE_STALE", "库存、原单或条款已变化，请重新取得报价")
    return q


def _issue(t, d, order_id, payments, constraints, version=1):
    opt = _offer(t, d["offer_ref"], constraints=constraints)
    ticket_ref = _id("ticket")
    ticket = {"ticket_ref": ticket_ref, "order_id": order_id, "fare_fen": opt["base_fen"],
              "provider_ref": opt["provider_ref"], "class_ref": opt["class_ref"], "mode": opt["mode"],
              "service_no": opt["service_no"], "passenger_ref": d["passenger_ref"], "offer_ref": opt["offer_ref"],
              "depart_at": opt["depart_at"], "arrive_at": opt["arrive_at"], "version": version,
              "state": "issued", "constraints": constraints, "payments": payments}
    ticket["ticket_no"] = _ticket_no(ticket)
    ticket.update(class_label=opt["class_label"], station_refs=opt["station_refs"])
    _save(t, "tickets", ticket_ref, ticket)
    for k, a in t.alerts.items():
        if a["state"] in {"watching", "notified"}:
            _save(t, "alerts", k, {**a, "state": "closed"})
    for k, i in t.intents.items():
        if i.get("passenger_ref") and i["passenger_ref"] != d["passenger_ref"]:
            continue
        if i["order_id"] in {p["order_id"] for p in payments} and i["state"] in {"ready","issuing","presale"}:
            _save(t, "intents", k, {**i, "state": "fulfilled", "ticket_ref": ticket_ref})
        elif not i["paid_fen"] and i["state"] in {"ready","waiting","held"}:
            _save(t, "intents", k, {**i, "state": "withdrawn"})
    return {"provider_state": "issued", "ticket_ref": ticket_ref}


def _fulfill_purchase(t, d, order_id):
    intent = d["intent"]
    parent = _parent_intent(t, d)
    c = parent["constraints"] if parent else t.constraints
    opt = _offer(t, d["offer_ref"], constraints=c)
    if intent == "withdraw":
        _save(t, "intents", parent["intent_id"], {**parent, "state": "withdrawn"})
        return {"provider_state": "withdrawn", "intent_id": parent["intent_id"]}
    if intent in {"hold", "presale", "waitlist"}:
        state = {"hold": "held", "presale": "presale", "waitlist": "waiting"}[intent]
        ref = _id("intent")
        rec = {"intent_id": ref, "order_id": order_id, "offer_ref": d["offer_ref"], "kind": intent,
               "state": state, "passenger_ref": d.get("passenger_ref"), "offer": _offer_snapshot(opt),
               "expires_at": d["hold_until"],
               "paid_fen": d["total_fen"], "cancellation_loss_fen": d["cancellation_loss_fen"],
               "constraints": c, "trip_version": t.version}
        _save(t, "intents", ref, rec)
        return {"provider_state": state, "intent_id": ref}
    if opt["variant"] == "pending_issue":
        ref = _id("intent")
        _save(t, "intents", ref, {"intent_id": ref, "order_id": order_id, "kind": intent, "state": "issuing",
                                 "offer_ref": opt["offer_ref"], "offer": _offer_snapshot(opt), "passenger_ref": d["passenger_ref"],
                                 "paid_fen": d["total_fen"], "constraints": c, "trip_version": t.version,
                                 "expires_at": None, "result_at": _iso(clock.now()+timedelta(minutes=2))})
        return {"provider_state": "issuing", "intent_id": ref}
    payments = [{"order_id": order_id, "amount_fen": d["total_fen"]}]
    if parent:
        payments.insert(0, {"order_id": parent["order_id"], "amount_fen": parent["paid_fen"]})
    return _issue(t, d, order_id, payments, c)


def _fulfill_aftersale(t, d, order_id):
    old = t.tickets[d["ticket_ref"]]
    op = d["op"]
    _save(t, "tickets", old["ticket_ref"], {**old, "state": "refunded" if op == "refund" else "exchanged",
                                          "version": old["version"]+1, "aftersale_order_id": order_id})
    if op == "refund":
        return {"provider_state": "refund_accepted", "ticket_ref": old["ticket_ref"]}
    # 新票的可退款保留每笔实付的原单。改签费不计入新票票面价值。
    removed = _refund_parts(old["payments"], min(old["fare_fen"], max(0, old["fare_fen"]-d["new_fen"])))
    less = {p["order_id"]: p["amount_fen"] for p in removed}
    payments = [{"order_id": p["order_id"], "amount_fen": p["amount_fen"]-less.get(p["order_id"], 0)}
                for p in old["payments"] if p["amount_fen"] > less.get(p["order_id"], 0)]
    if d["new_fen"] > old["fare_fen"]:
        payments.append({"order_id": order_id, "amount_fen": d["new_fen"]-old["fare_fen"]})
    result = _issue(t, {"offer_ref": d["new_offer_ref"], "passenger_ref": old["passenger_ref"]},
                    order_id, payments, old["constraints"], old["version"]+1)
    return {**result, "provider_state": "changed", "original_ticket_ref": old["ticket_ref"]}


def execute(db, uid, operation, details, order_id):
    """由银行网关完成逐笔授权和资金操作后回调；与银行写入同一事务。"""
    t = _trip(db, uid, details["trip_id"])
    if order_id in t.order_ids:
        return {}
    if operation in {"trip.change", "trip.refund"}:
        result = _fulfill_aftersale(t, details, order_id)
    else:
        result = _fulfill_purchase(t, details, order_id)
    t.order_ids = [*t.order_ids, order_id]
    return {"provider_order_ref": _id("travel_order"), **result}


def reconcile(db, uid, order):
    """仅轮询原机构受理结果。银行退款由共同对账器按原支付分账。"""
    require_module(db, uid, "travel")
    view = order.data
    t = _trip(db, uid, view["trip_id"])
    _scan(t)
    d = view["details"]
    if view["provider_state"] == "issuing":
        i = t.intents[view["intent_id"]]
        if i["state"] == "fulfilled":
            return {"provider_state": "issued", "ticket_ref": i["ticket_ref"]}
        if clock.now() >= _instant(i["result_at"]):
            return _issue(t, d, order.id, [{"order_id": order.id, "amount_fen": d["total_fen"]}], i["constraints"])
    if view.get("intent_id") and view.get("provider_state") not in {"issued", "issuing"}:
        return {"provider_state": t.intents[view["intent_id"]]["state"],
                "refund_ready": d["direction"] == "in"}
    if d["direction"] == "in":
        return {"refund_ready": True}
    return {}
