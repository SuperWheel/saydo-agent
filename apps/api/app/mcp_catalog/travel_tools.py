"""铁航共享一个关联。公开班次来自 travel._offers 的本地时刻/费率；办理工具只做测算和请求草案。"""

from datetime import date as Date, datetime, timedelta, timezone
from hashlib import sha256
from itertools import permutations

from .. import clock
from ..travel_schedule import (
    CITIES, LEGACY_SERVICES, LEGACY_VARIANTS, city_name, hub, legacy_route, legacy_service, scheduled_services,
)
from .ticket_catalogue import Registry

TZ = timezone(timedelta(hours=8))
DAY = "2026-12-01"
NOW = "2026-11-28T09:00:00+08:00"
TRIP = "trip_catalog_demo"
VARIANTS = LEGACY_VARIANTS
SERVICES = LEGACY_SERVICES
ORIGIN, DESTINATION = "上海", "杭州会场"


def instant(value):
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("请提供带时区的 ISO 日期时间")
    return moment.astimezone(TZ)


def stamp(moment):
    return moment.isoformat(timespec="seconds")


def at(day, hour):
    return instant(day + "T" + hour + "+08:00")


def delta(a, b):
    return int((instant(a) - instant(b)).total_seconds() // 60)


def plus(t, minutes):
    return stamp(instant(t) + timedelta(minutes=minutes))


def on_day(day, deadline):
    result = instant(deadline) if "T" in deadline else at(day, deadline)
    if result.date() != Date.fromisoformat(day):
        raise ValueError("截止时间应在本地行程日期内")
    return stamp(result)


def itinerary(date=DAY, from_place=ORIGIN, destination=DESTINATION):
    if not from_place.strip() or not destination.strip() or city_name(from_place) == city_name(destination):
        raise ValueError("请填写不同的出发地和目的地")
    Date.fromisoformat(date)
    return {"from_place": from_place, "destination": destination, "date": date}


def offer(mode="rail", variant="standard", date=DAY, as_of=NOW, *, mapped=False):
    if mode not in SERVICES or variant not in VARIANTS:
        raise ValueError("没有匹配的班次")
    service = legacy_service(mode, variant, ORIGIN, DESTINATION)
    return _offer_row(service, date, instant(as_of), ORIGIN, DESTINATION, mapped, legacy=True)


def _offer_ref(date, origin, destination, mode, identity):
    source = "|".join([TRIP, date, origin, destination, mode, identity])
    return "offer_" + sha256(source.encode()).hexdigest()[:24]


def _offer_row(service, date, now, origin, destination, mapped=False, *, legacy=False):
    mode, fare, variant = service.mode, service.base_fen, service.variant
    departure, arrival = (moment.replace(tzinfo=TZ) for moment in service.times(Date.fromisoformat(date)))
    created = instant(NOW)
    opens = created + timedelta(hours=2 if variant in {"standby", "paid_standby"} else 1)
    state = "available"
    if now >= departure:
        state = "departed"
    elif variant in {"presale", "unreleased"} and now < opens:
        state = "not_on_sale"
    elif variant in {"no_waitlist", "standby_timeout"} or (variant in {"standby", "paid_standby"} and now < opens):
        state = "sold_out"
    result = {
        "offer_ref": _offer_ref(date, origin, destination, mode, variant if legacy else service.service_no),
        "class_ref": mode + ".standard",
        "mode": mode,
        "variant": variant,
        "service_no": service.service_no,
        "class_label": service.class_label,
        "provider_ref": "travel." + mode,
        "departure_station": service.departure_station,
        "arrival_station": service.arrival_station,
        "depart_at": stamp(departure),
        "arrive_at": stamp(arrival),
        "base_fen": fare,
        "sale_state": state,
        "sale_at": stamp(opens) if state == "not_on_sale" else "",
        "wait_supported": variant in {"standby", "paid_standby", "standby_timeout"},
        "deposit_fen": 5000 if variant in {"presale", "paid_standby"} else 0,
    }

    if mapped:
        minutes, transfer = SERVICES[mode][-2:] if legacy else hub(mode, destination)[1:]
        result.update(
            transfer_minutes=minutes,
            transfer_fen=transfer,
            door_arrival=stamp(arrival + timedelta(minutes=minutes)),
            estimated_total_fen=fare + transfer,
        )
    return result


def board(date=DAY, as_of=NOW):
    return [offer(mode, variant, date, as_of) for mode in SERVICES for variant in VARIANTS]


def search_board(date=None, as_of=None, from_place=None, destination=None):
    now = instant(as_of) if as_of else clock.now().replace(tzinfo=TZ)
    date = date or now.date().isoformat()
    if from_place is None and destination is None:
        return board(date, stamp(now))
    origin, destination = city_name(from_place or ORIGIN), city_name(destination or DESTINATION)
    services = scheduled_services(Date.fromisoformat(date), origin, destination)
    if not services:
        raise ValueError("起终点须为不同城市。支持的城市为" + "、".join(CITIES))
    rows = board(date, stamp(now)) if legacy_route(origin, destination) else []
    return rows + [_offer_row(service, date, now, origin, destination) for service in services]


def lookup(offer_ref, date=DAY, as_of=None):
    for row in board(date, as_of or NOW):
        if row["offer_ref"] == offer_ref:
            return row
    day = Date.fromisoformat(date)
    for origin, destination in permutations(CITIES, 2):
        for service in scheduled_services(day, origin, destination):
            if _offer_ref(date, origin, destination, service.mode, service.service_no) == offer_ref:
                now = instant(as_of) if as_of else clock.now().replace(tzinfo=TZ)
                return _offer_row(service, date, now, origin, destination)
    raise ValueError("此日期及行程没有该班次引用，请重新查班次")


def best(rows, key):
    if not rows:
        raise ValueError("没有符合条件的班次")
    return min(rows, key=lambda row: row[key])


def compare_modes(budget_fen, arrive_by, date, map_connected=True, *, from_place=None, destination=None, as_of=None):
    deadline = on_day(date, arrive_by)
    if from_place is None and destination is None:
        options = [offer(mode, date=date, as_of=as_of or NOW, mapped=map_connected) for mode in SERVICES]
    else:
        destination = city_name(destination or DESTINATION)
        options = [row for row in search_board(date, as_of, from_place or ORIGIN, destination)
                   if row["variant"] == "standard" or row["variant"].startswith("scheduled.")]
        if map_connected:
            for row in options:
                _, minutes, transfer = hub(row["mode"], destination)
                row.update(transfer_minutes=minutes, transfer_fen=transfer,
                           door_arrival=plus(row["arrive_at"], minutes), estimated_total_fen=row["base_fen"] + transfer)
    for row in options:
        if not map_connected:
            row["fare_within_budget"] = row["base_fen"] <= budget_fen
            continue
        row.update(on_time=row["door_arrival"] <= deadline, within_budget=row["estimated_total_fen"] <= budget_fen)
        row["eligible"] = row["on_time"] and row["within_budget"] and row["sale_state"] == "available"
    return options


def request(intent, offer_ref, date, passenger_ref, grant_ref, as_of=None):
    row = lookup(offer_ref, date, as_of)
    if passenger_ref != "passenger-self-demo" or grant_ref != "grant-ticketing-demo":
        raise ValueError("演示仅支持已选本人的示例许可；场景中须重新核验本人披露授权")
    allowed = {
        "buy": row["sale_state"] == "available",
        "hold": row["sale_state"] == "available",
        "waitlist": row["sale_state"] == "sold_out" and row["wait_supported"],
        "presale": row["sale_state"] == "not_on_sale" and row["variant"] == "presale",
    }
    if not allowed[intent]:
        raise ValueError("当前班次状态与意向不匹配，请按原班次重新查询")
    return {
        "offer_ref": offer_ref,
        "class_ref": row["class_ref"],
        "intent": intent,
        "passenger_ref": passenger_ref,
        "grant_ref": grant_ref,
    }


def refund_parts(payments, refund_fen):
    left, result = refund_fen, []
    for entry in reversed(payments):
        amount = min(left, entry["amount_fen"])
        if amount:
            result.append({"order_id": entry["order_id"], "amount_fen": amount})
        left -= amount
    if left:
        raise ValueError("退款超出原支付金额")
    return result


def ensure_ref(ref, expected):
    if ref != expected:
        raise ValueError("没有找到本演示身份的该项记录")
    return ref


def checked_balance(base_fen, paid_fen):
    if paid_fen > base_fen:
        raise ValueError("原付款不得超过票面")
    return base_fen - paid_fen


def continuation(intent, offer_ref, date, passenger_ref, grant_ref, original):
    row = lookup(offer_ref, date)
    if row["variant"] != "presale" or (passenger_ref, grant_ref) != (
        "passenger-self-demo",
        "grant-ticketing-demo",
    ):
        raise ValueError("意向的班次或实名许可与演示预订单不匹配")
    key, expected = ("presale_order_ref", "deposit_demo") if intent == "balance" else ("intent_id", "intent_demo")
    return {
        "offer_ref": offer_ref,
        "class_ref": row["class_ref"],
        "intent": intent,
        "passenger_ref": passenger_ref,
        "grant_ref": grant_ref,
        key: ensure_ref(original, expected),
    }


def demo_ticket(ticket_ref):
    mode = {"ticket_demo_rail": "rail", "ticket_demo_air": "air"}.get(ticket_ref)
    if mode is None:
        raise ValueError("未找到本人的演示原票")
    row = offer(mode)
    return {
        "ticket_ref": ticket_ref,
        "offer_ref": row["offer_ref"],
        "class_ref": row["class_ref"],
        "order_id": ORDER if mode == "rail" else "demo_air_payment",
        "fare_fen": row["base_fen"],
        "state": "issued",
        "version": 1,
        "provider_ref": row["provider_ref"],
    }


def ensure_order(order_id):
    if order_id not in {ORDER, "demo_air_payment"}:
        raise ValueError("没有找到本人的演示原单")
    return order_id


def change_body(ticket_ref, new_offer_ref, date):
    original = demo_ticket(ticket_ref)
    row = lookup(new_offer_ref, date)
    if (
        date != DAY
        or row["offer_ref"] == original["offer_ref"]
        or row["provider_ref"] != original["provider_ref"]
        or row["sale_state"] != "available"
    ):
        raise ValueError("须选择原票同一行程、同一机构的其他可售班次")
    return {
        "ticket_ref": demo_ticket(ticket_ref)["ticket_ref"],
        "op": "change",
        "new_offer_ref": new_offer_ref,
        "class_ref": row["class_ref"],
    }


def preset(value, label, **kw):
    return (value, label, kw)


base_offer = offer(mapped=True)
ref = base_offer["offer_ref"]
STBY = offer(variant="standby")["offer_ref"]
DEPOSIT = offer(variant="presale")["offer_ref"]
TICKET = "ticket_demo_rail"
ORDER = "demo_trip_payment"
params = {
    "date": (DAY, "行程日期，YYYY-MM-DD。"),
    "as_of": (NOW, "模拟查询时刻，带时区 ISO 日期时间。"),
    "from_place": ("上海", "出发地名称。"),
    "destination": ("杭州会场", "目的地或会场引用。"),
    "arrive_by": ("14:00", "到会场截止时间，HH:MM 或同日带时区 ISO。"),
    "budget_fen": preset(38000, "全程预算上限，人民币分。", minimum=0),
    "event_ref": ("event-1-trip-2026-12-01", "日历返回的会议事件引用。"),
    "request_id": ("demo-trip-request", "同一次操作的幂等请求号。"),
    "mode": preset("rail", "交通方式，rail 铁路或 air 航空。", enum=list(SERVICES)),
    "variant": preset("standard", "机构演示班次情形。", enum=list(VARIANTS)),
    "offer_ref": (ref, "指定日期、行程中的班次引用，由 search_board 或 compare_modes 返回。"),
    "new_offer_ref": (offer(variant="later")["offer_ref"], "拟改签班次引用。"),
    "class_ref": ("rail.standard", "机构返回的席舱编码。"),
    "version": preset(1, "当前版本，从行程/意向/原票读取。", minimum=1),
    "expected_version": preset(1, "上次选中时保存的版本。", minimum=1),
    "depart_at": (base_offer["depart_at"], "班次出发时间，带时区 ISO。"),
    "arrive_at": (base_offer["arrive_at"], "班次到站或落地时间，带时区 ISO。"),
    "transfer_minutes": preset(25, "地图返回的抵达会场接驳分钟数。", minimum=0),
    "transfer_fen": preset(1200, "地图估计的接驳费用，分。", minimum=0),
    "base_fen": preset(33800, "单人票面金额，分。", minimum=0),
    "door_arrival": (base_offer["door_arrival"], "地图接驳后的预计到会场时刻，带时区 ISO。"),
    "buffer_minutes": preset(15, "另留的进站、会议或换乘缓冲分钟。", minimum=0),
    "map_connected": preset(True, "是否已关联地图，断开时仅比较班次与票面。", optional=True),
    "map_available": (True, "本次是否可使用地图估计。"),
    "passenger_ref": ("passenger-self-demo", "当前演示乘客引用，不接收证件号。"),
    "grant_ref": ("grant-ticketing-demo", "模拟许可引用，真实场景须向出行服务单独授权。"),
    "ticket_ref": (TICKET, "演示原票 ticket_demo_rail（铁路）或 ticket_demo_air（航空）。"),
    "intent_id": ("intent_demo", "本地已有票务意向引用 intent_demo。"),
    "order_id": (ORDER, "演示票款原单 demo_trip_payment（铁路）或 demo_air_payment（航空）。"),
    "alert_ref": ("alert_demo", "本地开售提醒引用 alert_demo。"),
    "expires_at": ("2026-11-28T12:00:00+08:00", "提醒、意向或报价有效截止，带时区 ISO。"),
    "kind": preset("on_sale", "提醒类型，开售或余票。", enum=["on_sale", "availability"]),
    "state": ("watching", "机构记录的当前状态。"),
    "bank_state": ("paid", "银行回执状态，例如 paid。"),
    "provider_state": ("issuing", "机构订单状态，例如 issuing 或 issued。"),
    "deposit_fen": preset(5000, "机构所需订金，分。", minimum=0),
    "paid_fen": preset(5000, "原意向实付金额，分。", minimum=0),
    "loss_fen": preset(1000, "按原意向约定的最高取消损失，分。", minimum=0),
    "payments": preset(
        [{"order_id": "deposit_demo", "amount_fen": 5000}, {"order_id": ORDER, "amount_fen": 28800}],
        "原支付按时间升序，每笔含 order_id、amount_fen（分）。",
        items={
            "type": "object",
            "required": ["order_id", "amount_fen"],
            "properties": {"order_id": {"type": "string"}, "amount_fen": {"type": "integer", "minimum": 0}},
        },
    ),
    "refund_fen": preset(32000, "拟按原路退回的金额，分。", minimum=0),
    "new_fen": preset(35800, "新班次票面，分。", minimum=0),
    "reason": ("会议改期", "申请调整的原因，仅供演示计划备注。"),
    "travel_connected": (True, "出行服务是否仍关联。"),
    "last_read_at": (NOW, "最近一次机构状态读取时间。"),
    "start_at": (base_offer["depart_at"], "另一段日程开始时刻。"),
    "end_at": (base_offer["arrive_at"], "另一段日程结束时刻。"),
    "service_no": ("G7301", "完整机构车次或航班号，如 G7301。"),
    "alert_state": ("watching", "提醒状态。"),
    "intent_state": ("waiting", "机构意向状态。"),
    "ticket_state": ("issued", "原票状态。"),
    "issued_at": (NOW, "机构受理或报价时间，带时区 ISO。"),
}
r = Registry("travel", params)
add = r.add
PUBLIC = "使用出行关联的公开模拟班次；读取不取得实名资料，不触发扣款。"
PRIVATE = "仅演示本人记录和引用；实名办理需出行 ticketing/identity 披露许可，报价后由原银行逐笔确认、核身。"
AFTER = "仅演示本人原票售后；正式退改须经原行程接口和原银行逐笔红级确认，退款按原支付来源。"
ROOT = "app/scenes/travel.py:"


def group(section, methods, handoff, fallback, permission=PUBLIC):
    r.group(section, [ROOT + m for m in methods.split()], handoff, fallback, permission)


group(
    "创建或修改出差计划，A03/A14",
    "_validate_constraints create_trip edit_trip",
    "将 from_place、destination、date、arrive_by、budget_fen 传给 POST /api/scene/trips；返回 trip_id 留给 options。",
    "缺少日期、到达时限或地点时向用户补问；版本冲突先刷新原行程。",
)
add(
    "route_constraints",
    "核对起终点与日期",
    "我从上海到杭州开会，先核对行程地点。",
    "date from_place destination",
    "route",
    "返回已核对的创建行程地点和日期。",
    itinerary,
)
add(
    "normalize_deadline",
    "统一到会场截止时刻",
    "下午两点到会场，换成完整时间。",
    "date arrive_by",
    "deadline",
    "返回北京时间含日期截止值。",
    lambda date, arrive_by: on_day(date, arrive_by),
)
add(
    "departure_horizon",
    "计算距离出发的整分钟数",
    "离出发还有几分钟？",
    "depart_at as_of",
    "minutes_to_depart",
    "正数为尚未出发，负数为已出发。",
    lambda depart_at, as_of: delta(depart_at, as_of),
)
add(
    "event_trip_draft",
    "从日历会议组装行程请求",
    "把日历会议变成出差计划草案。",
    "date from_place destination arrive_by budget_fen event_ref request_id",
    "body",
    "返回含会议引用的 Create 请求体。",
    lambda date, from_place, destination, arrive_by, budget_fen, event_ref, request_id: {
        **itinerary(date, from_place, destination),
        "arrive_by": on_day(date, arrive_by),
        "budget_fen": budget_fen,
        "event_ref": event_ref,
        "request_id": request_id,
    },
)
add(
    "manual_trip_draft",
    "手填无日历的行程请求",
    "日历没关联，我自己填出差日期和预算。",
    "date from_place destination arrive_by budget_fen request_id",
    "body",
    "返回无需事件引用的 Create 请求体。",
    lambda date, from_place, destination, arrive_by, budget_fen, request_id: {
        **itinerary(date, from_place, destination),
        "arrive_by": on_day(date, arrive_by),
        "budget_fen": budget_fen,
        "request_id": request_id,
    },
)
add(
    "reschedule_meeting",
    "准备会期与截止时间联动变更",
    "会议改到另外一天，行程截止也跟着改。",
    "date arrive_by expected_version",
    "patch",
    "返回行程补丁，含日期、时限、期望版本。",
    lambda date, arrive_by, expected_version: {
        "date": date,
        "arrive_by": on_day(date, arrive_by),
        "expected_version": expected_version,
    },
)
add(
    "revise_budget",
    "准备只调整全程预算",
    "行程时间照旧，把预算改到380元。",
    "budget_fen expected_version",
    "patch",
    "返回预算补丁及版本。",
    lambda budget_fen, expected_version: {"budget_fen": budget_fen, "expected_version": expected_version},
)
add(
    "check_trip_version",
    "判断已选方案是否须重新核价",
    "我在另一台设备改了行程，之前的价还能用吗？",
    "expected_version version",
    "must_requote",
    "行程版本变化返回真。",
    lambda expected_version, version: expected_version != version,
)
add(
    "meeting_overlap",
    "检测出行期间与另一日程重叠",
    "这段车程和我的另一个会撞时间吗？",
    "depart_at arrive_at start_at end_at",
    "overlap_minutes",
    "两个时间区间的相交分钟数。",
    lambda depart_at, arrive_at, start_at, end_at: max(
        0,
        int(
            (min(instant(arrive_at), instant(end_at)) - max(instant(depart_at), instant(start_at))).total_seconds()
            // 60
        ),
    ),
)
add(
    "deadline_feasibility",
    "判断行程截止是否已过",
    "这个会还来得及创建行程吗？",
    "date arrive_by as_of",
    "future_deadline",
    "截止仍在查询时间之后时返回真。",
    lambda date, arrive_by, as_of: instant(on_day(date, arrive_by)) > instant(as_of),
)

group(
    "公开铁航候选，A14/A15",
    "_offers _offer options",
    "从候选取 offer_ref、class_ref、date 交给 travel.offer_detail 或所选报价请求。",
    "班次引用不匹配应按原行程日期重查；无结果时放宽条件。",
)
add(
    "search_board",
    "查指定日期铁航全部班次",
    "列出当天高铁和航班的所有候选。",
    "date as_of from_place destination",
    "options",
    "提供起终点可查询七天滚动班次；省略起终点时重放上海至杭州的固定样例。",
    search_board,
    examples={"date": DAY, "as_of": NOW},
    optional=("date", "as_of", "from_place", "destination"),
)
add(
    "offer_detail",
    "按行程与引用展开所选班次",
    "我选了这班车，详细信息是什么？",
    "offer_ref date as_of",
    "offer",
    "返回此引用的班次、票价、席舱和库存状态。",
    lookup,
)
add(
    "resolve_service_number",
    "用车次或航班号定位选项",
    "帮我找到 G7301 对应的选项。",
    "service_no date",
    "matches",
    "精确匹配机构班号，返回可供后续选择的记录。",
    lambda service_no, date: [x for x in board(date) if x["service_no"].upper() == service_no.strip().upper()],
)
add(
    "available_inventory",
    "过滤可直接购买的席位",
    "只看现在有票的班次。",
    "date as_of mode",
    "available",
    "限所选交通方式，返回当前可售项。",
    lambda date, as_of, mode: [
        x for x in board(date, as_of) if x["mode"] == mode and x["sale_state"] == "available"
    ],
)
add(
    "upcoming_sales",
    "查尚未开售班次与开售时点",
    "哪几班尚未开售，几点开？",
    "date as_of",
    "sales",
    "每项含 offer_ref 与 sale_at，可创建开售提醒。",
    lambda date, as_of: [
        {"offer_ref": x["offer_ref"], "sale_at": x["sale_at"]}
        for x in board(date, as_of)
        if x["sale_state"] == "not_on_sale"
    ],
)
add(
    "standby_inventory",
    "定位售罄但允许候补的班次",
    "没票的里面哪些能候补？",
    "date as_of",
    "waitlist_options",
    "返回售罄又支持候补的班次和订金。",
    lambda date, as_of: [x for x in board(date, as_of) if x["sale_state"] == "sold_out" and x["wait_supported"]],
)
add(
    "watch_only_inventory",
    "找出仅可设余票提醒的售罄班次",
    "哪些班次卖完了而且不能排候补？",
    "date as_of",
    "watch_only",
    "只保留售罄且机构不支持候补的班次。",
    lambda date, as_of: [
        x for x in board(date, as_of) if x["sale_state"] == "sold_out" and not x["wait_supported"]
    ],
)
add(
    "find_next_departure",
    "找查询时刻后的最早可售班次",
    "还有哪班最早能出发？",
    "date as_of",
    "next_offer",
    "按实际发车时间最早选一班可售方案。",
    lambda date, as_of: best([x for x in board(date, as_of) if x["sale_state"] == "available"], "depart_at"),
)
add(
    "class_match",
    "核验班次是否支持指定席舱",
    "这个二等座编码和车次匹配吗？",
    "offer_ref date class_ref",
    "class_matches",
    "所选席舱属于此班次时为真。",
    lambda offer_ref, date, class_ref: lookup(offer_ref, date)["class_ref"] == class_ref,
)
add(
    "inventory_counts",
    "按销售状态汇总席位选项数",
    "铁路现在可买和售罄的班次各有多少？",
    "mode date as_of",
    "counts",
    "四种销售状态分别计数。",
    lambda mode, date, as_of: {
        k: sum(x["sale_state"] == k and x["mode"] == mode for x in board(date, as_of))
        for k in ["available", "sold_out", "not_on_sale", "departed"]
    },
)
group(
    "差旅预算和到会可行性，A03/A14",
    "_offers options _deadline",
    "比较结果中选中 offer_ref、class_ref 传给 travel.prepare_buy；estimated_total_fen 仅用于预算。",
    "缺地图时只能比较票面和时刻；预算或截止不满足时改约束重新查询。",
)
add(
    "compare_modes",
    "按预算与到会截止比较高铁和飞机",
    "380元以内下午两点前到会场，火车和飞机怎么选？",
    "budget_fen arrive_by date map_connected from_place destination as_of",
    "options",
    "提供起终点可比较当地班次；地图可用时增加接驳、门到门费用与达标判断。",
    compare_modes,
    optional=("from_place", "destination", "as_of"),
)
add(
    "door_total",
    "合计票面与地面交通预算",
    "车票和到会场打车一共多少？",
    "base_fen transfer_fen",
    "estimated_total_fen",
    "两项费用之和，人民币分。",
    lambda base_fen, transfer_fen: base_fen + transfer_fen,
)
add(
    "fare_headroom",
    "算购买票面后的接驳预算",
    "只算车票后还剩多少钱换乘？",
    "budget_fen base_fen",
    "remaining_fen",
    "预算减票面，负值代表票面本身超支。",
    lambda budget_fen, base_fen: budget_fen - base_fen,
)
add(
    "budget_overrun",
    "量化全程费用超额",
    "票加接驳超过预算多少？",
    "budget_fen base_fen transfer_fen",
    "over_budget_fen",
    "全程费用超预算的部分，分。",
    lambda budget_fen, base_fen, transfer_fen: max(0, base_fen + transfer_fen - budget_fen),
)
add(
    "cheapest_open_fare",
    "选出票面最低的可售方案",
    "暂不考虑打车，哪张票最便宜？",
    "date as_of",
    "lowest_fare_offer",
    "仅比较可售票面，不计末段接驳。",
    lambda date, as_of: best([x for x in board(date, as_of) if x["sale_state"] == "available"], "base_fen"),
)
add(
    "fastest_onboard",
    "选乘车或飞行时长最短方案",
    "哪种方式在车上或飞机上时间最短？",
    "date as_of",
    "shortest_ride",
    "以到站减出发时间比较当前可售班次。",
    lambda date, as_of: best(
        [
            {**x, "ride_minutes": delta(x["arrive_at"], x["depart_at"])}
            for x in board(date, as_of)
            if x["sale_state"] == "available"
        ],
        "ride_minutes",
    ),
)
add(
    "fare_difference",
    "对比换选另一班的票面价差",
    "换成下一班票面要多花多少？",
    "offer_ref new_offer_ref date",
    "fare_delta_fen",
    "新票减原票的差额，不含改签费。",
    lambda offer_ref, new_offer_ref, date: lookup(new_offer_ref, date)["base_fen"]
    - lookup(offer_ref, date)["base_fen"],
)
add(
    "deadline_margin",
    "计算到会后的提前量",
    "按地图估算能提前几分钟到？",
    "date arrive_by door_arrival",
    "margin_minutes",
    "截止减抵达，负数代表迟到。",
    lambda date, arrive_by, door_arrival: delta(on_day(date, arrive_by), door_arrival),
)
add(
    "depart_window",
    "找指定时间窗内可出发的班次",
    "只能在这两个时刻之间出发，剩下哪些班次？",
    "date start_at end_at",
    "window_offers",
    "只保留可售且出发时间落在闭区间内的方案。",
    lambda date, start_at, end_at: [
        x
        for x in board(date)
        if x["sale_state"] == "available" and instant(start_at) <= instant(x["depart_at"]) <= instant(end_at)
    ],
)
add(
    "budget_rank",
    "按票面排列买得起的班次",
    "把我买得起的票按价格排一下。",
    "budget_fen date as_of",
    "ranked",
    "不计未询价接驳，按票价及出发时间升序。",
    lambda budget_fen, date, as_of: sorted(
        [x for x in board(date, as_of) if x["sale_state"] == "available" and x["base_fen"] <= budget_fen],
        key=lambda x: (x["base_fen"], x["depart_at"]),
    ),
)

group(
    "出行与地图及行程交接，A03/A14",
    "_offers trip_view",
    "将 arrival_station、arrive_at 交地图询价，再用 travel.door_arrival；时刻为北京时间。",
    "如无接驳报价，请先查地图或手动提供耗时，不推断能否到会。",
)
add(
    "arrival_handoff",
    "提取末段接驳查询起点",
    "车到哪一站、几点到？拿去查接驳。",
    "offer_ref date",
    "arrival",
    "含 arrival_station、arrive_at，供地图查到会场路径。",
    lambda offer_ref, date: {k: lookup(offer_ref, date)[k] for k in ["arrival_station", "arrive_at"]},
)
add(
    "origin_handoff",
    "提取出发前去站点的目的地",
    "出门去哪个站，最晚几点前到站？",
    "offer_ref date buffer_minutes",
    "station_access",
    "含出发站和扣除进站缓冲后的最晚到站时刻。",
    lambda offer_ref, date, buffer_minutes: {
        "departure_station": lookup(offer_ref, date)["departure_station"],
        "latest_station_arrival": plus(lookup(offer_ref, date)["depart_at"], -buffer_minutes),
    },
)
add(
    "door_arrival",
    "把班次到站换算为到会场时刻",
    "高铁十三点到，再接驳25分钟，几点到会场？",
    "arrive_at transfer_minutes",
    "door_arrival",
    "到站时刻加显式传入的接驳分钟，返回带时区 ISO。",
    lambda arrive_at, transfer_minutes: plus(arrive_at, transfer_minutes),
)
add(
    "latest_station_arrival",
    "由会议截止倒推最晚到站时刻",
    "必须两点到会场，倒推能选多晚到站的票？",
    "date arrive_by transfer_minutes",
    "latest_arrive_at",
    "会议截止减地图接驳时长。",
    lambda date, arrive_by, transfer_minutes: plus(on_day(date, arrive_by), -transfer_minutes),
)
add(
    "max_transfer_duration",
    "估算到会约束允许的最大接驳时长",
    "我的落地时刻到会议最多能留多久打车？",
    "arrive_at date arrive_by",
    "max_transfer_minutes",
    "会议截止减落地时刻，可为负。",
    lambda arrive_at, date, arrive_by: delta(on_day(date, arrive_by), arrive_at),
)
add(
    "boarding_reminder",
    "倒推进站提醒时刻",
    "出发前十五分钟提醒我准备进站。",
    "depart_at buffer_minutes",
    "remind_at",
    "返回可传日历的提醒时刻。",
    lambda depart_at, buffer_minutes: plus(depart_at, -buffer_minutes),
)
add(
    "onboard_interval",
    "提取乘车时段供日历避让",
    "给日历留出我在路上的这段时间。",
    "offer_ref date",
    "interval",
    "返回起止时刻和班次标题。",
    lambda offer_ref, date: {
        "start_at": lookup(offer_ref, date)["depart_at"],
        "end_at": lookup(offer_ref, date)["arrive_at"],
        "title": lookup(offer_ref, date)["service_no"],
    },
)
add(
    "connection_buffer",
    "检查两段交通的换乘时间是否足够",
    "到站后接下一班，预留十五分钟够吗？",
    "arrive_at depart_at buffer_minutes",
    "connection_ok",
    "下一段出发与上一段抵达间隔达到缓冲要求时为真。",
    lambda arrive_at, depart_at, buffer_minutes: delta(depart_at, arrive_at) >= buffer_minutes,
    examples={"depart_at": DAY + "T14:00:00+08:00"},
)
add(
    "delay_tolerance",
    "计算扣除进场缓冲后的延误容忍量",
    "还得提前十五分钟入场，车最多能晚到多久？",
    "date arrive_by door_arrival buffer_minutes",
    "delay_room_minutes",
    "到会余量减入场预留，负值表示计划已不满足。",
    lambda date, arrive_by, door_arrival, buffer_minutes: delta(on_day(date, arrive_by), door_arrival)
    - buffer_minutes,
)
add(
    "missing_map_view",
    "生成地图断开时的票务摘要",
    "地图关了，先告诉我确定的班次信息。",
    "offer_ref date",
    "unmapped_option",
    "只显示票面、席舱、站点、时刻与班次销售状态。",
    lambda offer_ref, date: {
        k: lookup(offer_ref, date)[k]
        for k in ["offer_ref", "service_no", "base_fen", "class_ref", "arrival_station", "arrive_at", "sale_state"]
    },
)


def prepare_alert(offer_ref, date, as_of, kind, expires_at, request_id):
    row = lookup(offer_ref, date, as_of)
    if not instant(as_of) < instant(expires_at) <= instant(row["depart_at"]):
        raise ValueError("提醒截止须在现在之后、出发之前")
    if row["sale_state"] != {"on_sale": "not_on_sale", "availability": "sold_out"}[kind]:
        raise ValueError("当前班次不需要此类提醒")
    return {"offer_ref": offer_ref, "kind": kind, "expires_at": expires_at, "request_id": request_id}


group(
    "班次关注与提醒，A15",
    "watch unwatch _scan",
    "将提醒草案发原行程 alerts；收到通知后用 offer_ref 重查，通知不占席。",
    "已开售/已恢复时重新查询；已过截止请重新设置。",
)
add(
    "alert_kind",
    "由销售状态选择提醒类型",
    "这班车应该设开售提醒还是余票提醒？",
    "offer_ref date as_of",
    "suggested_kind",
    "未开售建议 on_sale，售罄建议 availability，其余无提醒。",
    lambda offer_ref, date, as_of: {"not_on_sale": "on_sale", "sold_out": "availability"}.get(
        lookup(offer_ref, date, as_of)["sale_state"], "none"
    ),
    examples={"offer_ref": DEPOSIT},
)
add(
    "sale_countdown",
    "计算开售倒计时",
    "这班预售票距离正式开卖还有几分钟？",
    "offer_ref date as_of",
    "minutes_to_sale",
    "未开售时的剩余分钟数，其他状态为零。",
    lambda offer_ref, date, as_of: max(0, delta(lookup(offer_ref, date, as_of)["sale_at"] or as_of, as_of)),
    examples={"offer_ref": DEPOSIT},
)
add(
    "prepare_alert",
    "组装有效的开售或余票提醒",
    "帮我准备这班车开售提醒。",
    "offer_ref date as_of kind expires_at request_id",
    "alert_body",
    "可交 POST alerts 的关注请求，不产生票号或支付义务。",
    prepare_alert,
    examples={"offer_ref": DEPOSIT},
)
add(
    "alert_deadline",
    "校验关注截止范围",
    "我设置的关注截止时间有效吗？",
    "as_of expires_at depart_at",
    "valid_window",
    "须晚于当前时刻且不晚于出发。",
    lambda as_of, expires_at, depart_at: instant(as_of) < instant(expires_at) <= instant(depart_at),
)
add(
    "alert_dedup",
    "构造重复关注比对条件",
    "两台手机设的是同一条提醒吗？",
    "offer_ref kind expires_at",
    "identity",
    "以班次、提醒种类、换算为北京时间的截止时刻比对。",
    lambda offer_ref, kind, expires_at: [offer_ref, kind, stamp(instant(expires_at))],
)
add(
    "alert_expiry",
    "判断提醒是否需停止扫描",
    "我设的关注到期了吗？",
    "expires_at as_of",
    "expired",
    "查询时刻达到截止即过期。",
    lambda expires_at, as_of: instant(as_of) >= instant(expires_at),
)
add(
    "preview_scan",
    "模拟一次关注扫描的状态变化",
    "开售时扫描一次提醒会怎样？",
    "offer_ref date as_of expires_at alert_state",
    "next_state",
    "到期过期，未到期且可售变 notified，终态保持原值。",
    lambda offer_ref, date, as_of, expires_at, alert_state: alert_state
    if alert_state != "watching"
    else "expired"
    if instant(as_of) >= instant(expires_at)
    else "notified"
    if lookup(offer_ref, date, as_of)["sale_state"] == "available"
    else "watching",
)
add(
    "withdraw_alert",
    "定位待撤销的原提醒",
    "不用跟踪了，准备撤回这条提醒。",
    "alert_ref",
    "delete_target",
    "原行程 DELETE alerts 的相对路径。",
    lambda alert_ref: "/alerts/" + ensure_ref(alert_ref, "alert_demo"),
)
add(
    "followup_from_notice",
    "从开售通知提取重新询价参数",
    "我收到了开售提醒，下一步看哪张票？",
    "offer_ref date",
    "query",
    "返回重新读取 offer_detail 所需的日期和引用。",
    lambda offer_ref, date: {"offer_ref": lookup(offer_ref, date)["offer_ref"], "date": date},
)
add(
    "reconnect_watch",
    "判断断联后是否还需跟踪",
    "重新连上出行服务了，原提醒继续吗？",
    "travel_connected alert_state expires_at as_of",
    "resume_poll",
    "仅已连接、仍关注且未超期时继续。",
    lambda travel_connected, alert_state, expires_at, as_of: travel_connected
    and alert_state == "watching"
    and instant(as_of) < instant(expires_at),
)


group(
    "免费预留与候补，A15/A16",
    "_purchase_details _scan _fulfill_purchase",
    "用 offer_ref、class_ref、intent、当前用户的 passenger_ref/grant_ref 请求原行程 quotes，报价走银行确认。",
    "售罄不可预留；不支持候补时转余票提醒；意向过期先查原单。",
    PRIVATE,
)
add(
    "prepare_hold",
    "组装限时免费预留请求",
    "先保留这张票，暂时不购票。",
    "offer_ref date passenger_ref grant_ref",
    "quote_body",
    "返回 intent=hold 的报价请求体。",
    lambda **k: request("hold", **k),
)
add(
    "prepare_waitlist",
    "组装机构候补请求",
    "帮我准备这班售罄列车的候补。",
    "offer_ref date passenger_ref grant_ref",
    "quote_body",
    "仅支持候补的售罄班次可生成 waitlist 报价体。",
    lambda **k: request("waitlist", **k),
    examples={"offer_ref": STBY},
)
add(
    "hold_expiry",
    "计算免费预留到期时刻",
    "我的免费席位最多能保留到几点？",
    "as_of depart_at",
    "hold_until",
    "取办理后30分钟与出发时刻中较早者。",
    lambda as_of, depart_at: min(plus(as_of, 30), stamp(instant(depart_at))),
)
add(
    "waitlist_expiry",
    "计算候补机构受理期限",
    "候补最长等到什么时候？",
    "as_of depart_at",
    "wait_until",
    "取办理后240分钟与出发时刻中较早者。",
    lambda as_of, depart_at: min(plus(as_of, 240), stamp(instant(depart_at))),
)
add(
    "waitlist_terms",
    "提取候补的资金与损失条款",
    "候补要预付款吗，取消会损失多少钱？",
    "offer_ref date",
    "terms",
    "返回机构候补能力、所需订金和取消损失，单位分。",
    lambda offer_ref, date: {
        "wait_supported": lookup(offer_ref, date)["wait_supported"],
        "deposit_fen": lookup(offer_ref, date)["deposit_fen"],
        "cancellation_loss_fen": 1000 if lookup(offer_ref, date)["deposit_fen"] else 0,
    },
    examples={"offer_ref": offer(variant="paid_standby")["offer_ref"]},
)
add(
    "waitlist_risk",
    "区分有款与无款候补确认等级",
    "这笔候补需要哪一级银行确认？",
    "deposit_fen loss_fen",
    "risk",
    "存在扣款或取消损失须 RED；无款无损为 YELLOW。",
    lambda deposit_fen, loss_fen: "RED" if deposit_fen or loss_fen else "YELLOW",
)
add(
    "intent_availability",
    "判断意向是否可转就绪",
    "候补现在可以重新申请买票了吗？",
    "offer_ref date as_of intent_state expires_at",
    "ready",
    "未过期、等待中且班次已经可售时为真。",
    lambda offer_ref, date, as_of, intent_state, expires_at: intent_state in {"waiting", "presale"}
    and instant(as_of) < instant(expires_at)
    and lookup(offer_ref, date, as_of)["sale_state"] == "available",
)
add(
    "intent_expiry_route",
    "判断意向过期后的处理路径",
    "候补超时了，订金怎么办？",
    "intent_state paid_fen",
    "next_step",
    "有款过期查原单办理撤回，无款过期释放。",
    lambda intent_state, paid_fen: "withdraw_original"
    if intent_state == "expired" and paid_fen
    else "released"
    if intent_state == "expired"
    else "track_original",
    examples={"intent_state": "expired"},
)
add(
    "parallel_waitlist",
    "核对两个候补是否分属铁航机构",
    "这两个候补能否分别向两个机构申请？",
    "offer_ref new_offer_ref date",
    "distinct_providers",
    "分别属于不同票方且两者均支持候补时为真。",
    lambda offer_ref, new_offer_ref, date: lookup(offer_ref, date)["provider_ref"]
    != lookup(new_offer_ref, date)["provider_ref"]
    and all(lookup(ref, date)["wait_supported"] for ref in (offer_ref, new_offer_ref)),
    examples={"offer_ref": STBY, "new_offer_ref": offer(mode="air", variant="standby")["offer_ref"]},
)
add(
    "intent_version_check",
    "识别状态刷新使意向版本失效",
    "旧候补卡还对应最新的机构意向吗？",
    "intent_id version expected_version",
    "usable_intent",
    "原意向存在且版本匹配才可沿用其引用。",
    lambda intent_id, version, expected_version: bool(ensure_ref(intent_id, "intent_demo"))
    and version == expected_version,
)

group(
    "订金、尾款与原意向撤回，A16",
    "_purchase_details _parent_intent _refund_parts",
    "取原意向、原预订单、乘客和许可引用；正式报价与逐笔确认须在原银行流程进行。",
    "无原预订单、乘客不一致或已退款时停止，查询原订单。",
    PRIVATE,
)
add(
    "prepare_deposit",
    "组装有损预售订金请求",
    "这班还没开售，帮我准备预订的报价请求。",
    "offer_ref date passenger_ref grant_ref",
    "quote_body",
    "返回 presale 请求，仅演示支持订金的预售班次。",
    lambda **k: request("presale", **k),
    examples={"offer_ref": DEPOSIT},
)
add(
    "deposit_balance",
    "计算扣除已付订金后的尾款",
    "已经付了50元订金，剩下还要多少？",
    "base_fen paid_fen",
    "balance_due_fen",
    "票面减已付金额；已付超出票面拒绝计算。",
    lambda base_fen, paid_fen: checked_balance(base_fen, paid_fen),
)
add(
    "commitment_breakdown",
    "拆分购票承诺的当前与后续金额",
    "这次预售现在付多少，后面还要多少？",
    "base_fen deposit_fen",
    "commitment",
    "分别列示订金、待付尾款与最终票面。",
    lambda base_fen, deposit_fen: {
        "due_now_fen": deposit_fen,
        "balance_due_fen": checked_balance(base_fen, deposit_fen),
        "fare_fen": base_fen,
    },
)
add(
    "withdraw_refund",
    "估算原意向撤回可退额",
    "撤回预售后能退回多少？",
    "paid_fen loss_fen",
    "refund_fen",
    "原实付扣取消损失且不低于零。",
    lambda paid_fen, loss_fen: max(0, paid_fen - loss_fen),
)
add(
    "loss_exposure",
    "量化撤回后实际保留损失",
    "即使损失上限更高，最多损失已付的多少？",
    "paid_fen loss_fen",
    "retained_fen",
    "按实付与取消损失上限的较小者计算。",
    lambda paid_fen, loss_fen: min(paid_fen, loss_fen),
)
add(
    "prepare_balance",
    "关联原预订单准备尾款请求",
    "到付尾款了，沿原订金单继续。",
    "offer_ref date order_id passenger_ref grant_ref",
    "quote_body",
    "含 presale_order_ref，须在真实行程重核意向、已付额与实名许可。",
    lambda offer_ref, date, order_id, passenger_ref, grant_ref: continuation(
        "balance", offer_ref, date, passenger_ref, grant_ref, order_id
    ),
    examples={"offer_ref": DEPOSIT, "order_id": "deposit_demo"},
)
add(
    "prepare_withdraw",
    "关联原意向准备撤回请求",
    "把我原来那笔候补意向撤回。",
    "offer_ref date intent_id passenger_ref grant_ref",
    "quote_body",
    "含 intent_id，资金损失与退款在原银行重新确认。",
    lambda offer_ref, date, intent_id, passenger_ref, grant_ref: continuation(
        "withdraw", offer_ref, date, passenger_ref, grant_ref, intent_id
    ),
    examples={"offer_ref": DEPOSIT},
)
add(
    "deposit_budget",
    "判断订金能否覆盖而总价仍超预算",
    "我够付订金，最后买票也够吗？",
    "budget_fen base_fen deposit_fen",
    "affordability",
    "分别判断能否付订金与能否覆盖全价。",
    lambda budget_fen, base_fen, deposit_fen: {
        "can_deposit": deposit_fen <= budget_fen,
        "can_cover_full_fare": base_fen <= budget_fen,
    },
)
add(
    "withdraw_direction",
    "识别撤回是否产生原路入账",
    "这次撤回会有银行退款吗？",
    "paid_fen loss_fen",
    "direction",
    "预计退款大于零为 in，其他为 none。",
    lambda paid_fen, loss_fen: "in" if paid_fen > loss_fen else "none",
)
add(
    "deposit_receipt_gap",
    "核对撤回后仍待入账的金额",
    "已到账一部分，原订金还差多少没退？",
    "paid_fen loss_fen refund_fen",
    "outstanding_refund_fen",
    "应退金额减已到账，可用于原单对账。",
    lambda paid_fen, loss_fen, refund_fen: max(0, paid_fen - loss_fen - refund_fen),
    examples={"refund_fen": 1000},
)

group(
    "实名购票与机构回执，A05/A17",
    "_permission _purchase_details _issue reconcile",
    "用当前行程真实的 offer_ref、class_ref、实名授权调用 quotes，再传实际 quote_ref/version 至原银行。",
    "不具备实名许可只看候选；已扣未出票查原单，不再提第二笔。",
    PRIVATE,
)
add(
    "prepare_buy",
    "为选定班次生成实名购票请求",
    "就买选中的高铁，先给我核价。",
    "offer_ref date passenger_ref grant_ref",
    "quote_body",
    "组装 buy 请求；目录不出具真实 quote_ref。",
    lambda **k: request("buy", **k),
)
add(
    "identity_scope",
    "限定票方向本人索取的披露范围",
    "购票需要向哪个服务提供哪些资料？",
    "passenger_ref",
    "disclosure",
    "只列收件服务、办理用途、乘客引用和 identity 类别。",
    lambda passenger_ref: {
        "recipient": "travel",
        "purpose": "ticketing",
        "subject_ref": passenger_ref,
        "context_ref": TRIP,
        "fields": ["identity"],
    },
)
add(
    "purchase_amount",
    "核对银行购票只含票面金额",
    "350元估价里银行实际出票要收多少？",
    "offer_ref date",
    "ticket_charge_fen",
    "仅取所选票面，不计地图接驳。",
    lambda offer_ref, date: lookup(offer_ref, date)["base_fen"],
)
add(
    "mutual_purchase_key",
    "识别同乘客互斥的购票意图",
    "同一个人选了铁和航，两次购票要怎么识别？",
    "passenger_ref",
    "intent_key",
    "同一行程同乘客买票及尾款共享匹配键。",
    lambda passenger_ref: "|".join([TRIP, passenger_ref, "buy"]),
)
add(
    "duplicate_ticket_guard",
    "判断已有票证是否阻止重买",
    "我已经有一张有效票了，还能重复买这趟吗？",
    "ticket_state",
    "block_duplicate_buy",
    "原票仍为 issued 时阻止重复购票。",
    lambda ticket_state: ticket_state == "issued",
)
add(
    "pending_issue_guard",
    "识别已支付未出票的原单",
    "钱扣了但是票还没出来，下一步怎么办？",
    "bank_state provider_state order_id",
    "recovery",
    "返回原单查询或一般查看路径，不产生新付款。",
    lambda bank_state, provider_state, order_id: {
        "action": "poll_original" if bank_state == "paid" and provider_state == "issuing" else "read_status",
        "order_id": ensure_order(order_id),
    },
)
add(
    "demo_ticket",
    "读取本人模拟票证",
    "把我已出的原票给我看看。",
    "ticket_ref",
    "ticket",
    "含原票号、班次、票面和有效状态，供售后查询。",
    demo_ticket,
)
add(
    "issue_poll_time",
    "计算待出模拟票的原单复查点",
    "机构正在出票，什么时候再查比较合适？",
    "issued_at",
    "poll_at",
    "pending_issue 样例受理后2分钟可复查。",
    lambda issued_at: plus(issued_at, 2),
)
add(
    "settle_other_intent",
    "判断出票后同乘客其他意向是否收束",
    "我买到票后，另一个无款候补还要留着吗？",
    "intent_state paid_fen",
    "after_issue_state",
    "活跃无款意向可撤回，有款意向保持待查。",
    lambda intent_state, paid_fen: "withdrawn"
    if not paid_fen and intent_state in {"waiting", "held", "ready"}
    else intent_state,
)
add(
    "close_alert",
    "识别出票后可关闭的提醒",
    "这趟票出了，之前的开售提醒会怎样？",
    "alert_state ticket_state",
    "after_issue_alert",
    "已出票时把 watching 或 notified 提醒标为 closed。",
    lambda alert_state, ticket_state: "closed"
    if ticket_state == "issued" and alert_state in {"watching", "notified"}
    else alert_state,
)

group(
    "原票退改报价，A18",
    "_aftersale_details quote_aftersale _refund_parts",
    "把本人原 ticket_ref 和所选新班次传原行程 aftersale-quotes；实际报价版本与原来源用于银行逐笔确认。",
    "原票失效、换机构、未过核验或过退改窗须停止；改用原行程查询。",
    AFTER,
)
add(
    "aftersale_cutoff",
    "计算原票停止售后的时刻",
    "这张票最晚几点之前能退改？",
    "depart_at",
    "cutoff",
    "出发前30分钟为截止时点。",
    lambda depart_at: plus(depart_at, -30),
)
add(
    "aftersale_eligibility",
    "判断原票状态与退改窗口",
    "我现在是否还能申请退改？",
    "ticket_state depart_at as_of",
    "eligible",
    "原票有效且距出发严格超过30分钟时为真。",
    lambda ticket_state, depart_at, as_of: ticket_state == "issued"
    and instant(as_of) < instant(plus(depart_at, -30)),
)
add(
    "refund_estimate",
    "按固定退票费估算原路退款",
    "338元高铁票退票要退我多少？",
    "base_fen",
    "refund_fen",
    "扣除18元固定退票费后预计退款，分。",
    lambda base_fen: max(0, base_fen - 1800),
)
add(
    "change_cashflow",
    "测算改签补款或退款",
    "改358元的新班次，还要补多少钱？",
    "base_fen new_fen",
    "change",
    "新票面减原票面加1000分手续费，拆成补款或退款。",
    lambda base_fen, new_fen: {
        "additional_fen": max(0, new_fen - base_fen + 1000),
        "refund_fen": max(0, base_fen - new_fen - 1000),
        "fee_fen": 1000,
    },
)
add(
    "change_provider",
    "判断改签目标是否同机构其他班次",
    "可不可以把高铁票直接改成飞机？",
    "offer_ref new_offer_ref date",
    "same_provider_other_offer",
    "新旧班次不同且同一机构时为真。",
    lambda offer_ref, new_offer_ref, date: offer_ref != new_offer_ref
    and lookup(offer_ref, date)["provider_ref"] == lookup(new_offer_ref, date)["provider_ref"],
)
add(
    "change_seat",
    "校验新班次有票且未过办理窗",
    "新班次还有可改签的席位吗？",
    "new_offer_ref date as_of",
    "available_for_change",
    "需可售且距新班次出发严格超过30分钟。",
    lambda new_offer_ref, date, as_of: lookup(new_offer_ref, date, as_of)["sale_state"] == "available"
    and instant(as_of) < instant(plus(lookup(new_offer_ref, date)["depart_at"], -30)),
)
add(
    "aftersale_quote_expiry",
    "计算售后报价最短有效期限",
    "这份退改报价还有效到什么时候？",
    "as_of depart_at",
    "expires_at",
    "办理后10分钟与原票退改截止中取较早值。",
    lambda as_of, depart_at: min(plus(as_of, 10), plus(depart_at, -30)),
)
add(
    "prepare_refund",
    "组装原票退票报价请求",
    "我决定退这张原票，先出退款报价。",
    "ticket_ref",
    "body",
    "含原票引用与 op=refund。",
    lambda ticket_ref: {"ticket_ref": demo_ticket(ticket_ref)["ticket_ref"], "op": "refund"},
)
add(
    "prepare_change",
    "组装同机构原票改签报价请求",
    "帮我把原票改到下一班，给出报价。",
    "ticket_ref new_offer_ref date",
    "body",
    "含原票、op=change、新班次和对应席舱。",
    lambda ticket_ref, new_offer_ref, date: change_body(ticket_ref, new_offer_ref, date),
)
add(
    "allocate_refund",
    "按末笔优先拆分原路退款",
    "订金和尾款分开付的，320元分别退哪两笔？",
    "payments refund_fen",
    "parts",
    "依逆支付顺序分派 order_id 与 amount_fen；超已付额拒绝。",
    refund_parts,
)

group(
    "行程恢复、对账和行程更新，A03/A17–A19",
    "trip_view _public_record _fulfill_aftersale reconcile",
    "从本人行程原单取得 order_id 或 ticket_ref，再进入银行回执或机构票证视图。",
    "对账结果不明按原单查询；断联时只使用已有本人回执，重连后刷新。",
    AFTER,
)
add(
    "payment_total",
    "核对分笔支付是否覆盖票面",
    "订金和尾款加起来等于票面吗？",
    "payments base_fen",
    "payment_check",
    "汇总原支付并展示与票面的差额，分。",
    lambda payments, base_fen: {
        "paid_total_fen": sum(p["amount_fen"] for p in payments),
        "difference_fen": sum(p["amount_fen"] for p in payments) - base_fen,
    },
)
add(
    "receipt_layers",
    "并列显示银行与票方结果",
    "银行回执和票方有没有出票分别怎么说？",
    "order_id bank_state provider_state",
    "receipt",
    "同一原单的 bank_state 和 provider_state 保持独立。",
    lambda order_id, bank_state, provider_state: {
        "order_id": ensure_order(order_id),
        "bank_state": bank_state,
        "provider_state": provider_state,
    },
)
add(
    "disconnect_view",
    "标注断联后可展示的历史信息",
    "出行服务关了还能看到什么？",
    "order_id travel_connected last_read_at",
    "history",
    "含原订单号、最后读取时刻与 stale 标志。",
    lambda order_id, travel_connected, last_read_at: {
        "order_id": ensure_order(order_id),
        "stale": not travel_connected,
        "as_of": stamp(instant(last_read_at)),
    },
)
add(
    "replacement_time_shift",
    "量化改签导致的到站时间变化",
    "改签后我会比原来晚几分钟到？",
    "offer_ref new_offer_ref date",
    "shift_minutes",
    "改签候选与原班次到站时刻之差。",
    lambda offer_ref, new_offer_ref, date: delta(
        lookup(new_offer_ref, date)["arrive_at"], lookup(offer_ref, date)["arrive_at"]
    ),
)
add(
    "replacement_itinerary",
    "提取改签后的日历更新草案",
    "改签成功后该怎么改我日历上的交通时段？",
    "new_offer_ref date ticket_ref",
    "calendar_patch",
    "原票关联及新班次、起止时刻，执行前须核对新票。",
    lambda new_offer_ref, date, ticket_ref: {
        "prior_ticket_ref": demo_ticket(ticket_ref)["ticket_ref"],
        "new_offer_ref": new_offer_ref,
        "start_at": lookup(new_offer_ref, date)["depart_at"],
        "end_at": lookup(new_offer_ref, date)["arrive_at"],
    },
)
add(
    "after_refund_itinerary",
    "标出退款后需要撤销的交通日程",
    "退票后哪些出行日程可以撤掉？",
    "ticket_ref ticket_state",
    "cleanup",
    "只有已退票状态才建议撤销原交通块。",
    lambda ticket_ref, ticket_state: {
        "ticket_ref": demo_ticket(ticket_ref)["ticket_ref"],
        "remove_transport_block": ticket_state == "refunded",
    },
    examples={"ticket_state": "refunded"},
)
add(
    "refund_source_count",
    "统计原路退款需要核对的支付笔数",
    "这次退款银行需要核对几笔原支付？",
    "payments refund_fen",
    "source_count",
    "实有退款分摊的原支付笔数。",
    lambda payments, refund_fen: len(refund_parts(payments, refund_fen)),
)
add(
    "refund_shortfall",
    "核对已入账金额与预期退票款",
    "扣完退票费以后，到账的钱对不对？",
    "base_fen refund_fen",
    "unreceived_fen",
    "预计可退减实际到账，正数尚待原单对账。",
    lambda base_fen, refund_fen: max(0, base_fen - 1800) - refund_fen,
)
add(
    "rebook_guard",
    "识别已使用原票须另建行程",
    "车已经开了，还可以沿原票改吗？",
    "ticket_state depart_at as_of",
    "next_action",
    "已用或已出发转新行程，有效未发转售后条件查询。",
    lambda ticket_state, depart_at, as_of: "new_itinerary"
    if ticket_state == "used" or instant(as_of) >= instant(depart_at)
    else "check_aftersale"
    if ticket_state == "issued"
    else "read_original",
)
add(
    "matched_order",
    "核验票证与付款原单的关联",
    "这张票确实对应这笔付款吗？",
    "ticket_ref order_id",
    "matches_fixture",
    "将本人演示票证的唯一订单引用与传入订单比对。",
    lambda ticket_ref, order_id: demo_ticket(ticket_ref)["order_id"] == order_id,
)
TOOLS = r.tools
