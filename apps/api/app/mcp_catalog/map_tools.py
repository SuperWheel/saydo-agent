"""Public-place transfer lookups and calculations for the A03/A14/A17 demos."""

from datetime import datetime, time, timedelta
from hashlib import sha256

from ..travel_schedule import CITIES, city_name
from .cal_catalog import TZ, data_field, instant, minutes, register, shift
from .geo_fixtures import (
    AIR,
    CITY_ROUTES,
    HUBS,
    RAIL,
    ROUTES,
    VENUE,
    changes,
    get,
    points,
    refs,
    ride_count,
    section,
    standard,
    summary,
    total,
    via,
)

TOOLS = []
F = {}


def f(key, kind, desc, sample, **rules):
    F[key] = data_field(kind, desc, sample, **rules)


f("mode", "string", "到达枢纽的票务方式，铁路 rail、航空 air", "rail", enum=["rail", "air"])
for k, desc, sample in [
    ("route_ref", "本地接驳路线号", RAIL),
    ("other_ref", "待比较的第二条本地接驳路线", "rail.taxi"),
    ("destination", "日历或行程给出的公开会场目的地", VENUE),
    ("from_place", "路线上的公开起点或抵达枢纽", HUBS["rail"]),
    ("waypoint", "路线上要核对的公开点位名", "会场西门"),
    ("method", "路段交通方式", "步行"),
    ("label", "路线中文名称", "铁路标准接驳"),
    ("basis", "计算口径或来源说明", "本地估价"),
    ("status", "便于展示的判断或服务状态", "可行"),
    ("note", "向用户展示的说明", "公开路线"),
    ("quote_ref", "地图试算快照引用，非支付报价号", "map-demo"),
    ("offer_ref", "上游演示班次引用", "rail-demo"),
    ("destination_ref", "可继续传递的公开目的地引用", VENUE),
    ("identifier", "用户输入的公开点位简称或全名", "会场"),
    ("opens", "本地服务开始 HH:MM", "06:00"),
    ("closes", "本地服务结束 HH:MM；24:00 表示次日零点", "22:30"),
    ("criterion", "路线优选指标 time、fee、walk 或 stairs", "time"),
    ("version", "本地路线夹具版本", "transfer-demo-v1"),
    ("saved_version", "保存的路线样例版本", "transfer-demo-v1"),
]:
    f(k, "string", desc, sample, minLength=1)
DAY = "2026-12-01T"
for k, desc, t in [
    ("arrive_at", "铁航到站或落地时刻", "13:00"),
    ("door_arrival", "预计到会场时刻", "13:25"),
    ("arrive_by", "必须到会场的截止时刻", "14:00"),
    ("as_of", "本次评估的演示时钟", "12:55"),
    ("issued_at", "本地估算生成时刻", "12:50"),
    ("expires_at", "地图估算失效时刻", "13:00"),
    ("depart_at", "接驳或去程出发时刻", "10:00"),
    ("ready_at", "预计可出发或可办理时刻", "13:00"),
    ("earliest_at", "最早可能到达时刻", "13:25"),
    ("latest_at", "最迟估计时刻", "13:31"),
    ("checkpoint_at", "经过某个公开点的时刻", "13:20"),
]:
    f(k, "string", desc + "，带时区 ISO 8601", DAY + t + ":00+08:00", format="date-time")
for k, desc, n in [
    ("transfer_minutes", "地面接驳的标称分钟", 25),
    ("transfer_fen", "接驳估算金额（分）", 1200),
    ("base_fen", "出行提供的单人票面价（分）", 33800),
    ("budget_fen", "本次预算上限（分）", 38000),
    ("estimated_total_fen", "含指定项目的地面或全程估价（分）", 35000),
    ("other_fen", "对比选项票价或固定杂费（分）", 32000),
    ("limit_fen", "接驳单项费用上限（分）", 2000),
    ("delay_minutes", "手填延误分钟", 8),
    ("buffer_minutes", "用户所需缓冲或办理分钟", 10),
    ("walk_m", "本段或全程步行距离（米）", 520),
    ("max_walk_m", "本人可接受的全程步行上限（米）", 800),
    ("stairs", "需经楼梯的段数", 1),
    ("pieces", "每位乘客的大件行李数", 1),
    ("stairs_limit", "可接受的楼梯段数", 0),
    ("transfers", "实际乘车间换乘次数", 0),
    ("max_transfers", "可接受的乘车间换乘次数", 1),
    ("duration_minutes", "计算所得持续分钟", 25),
    ("headway_minutes", "班次发车间隔；0 表示没有固定班次", 10),
    ("walking_minutes", "步行段分钟数", 9),
    ("capacity", "一车或一班演示容量（人）", 24),
    ("per_person_fen", "人均估算（分），向上取整", 1200),
    ("saved_fen", "节省或优惠金额（分）", 300),
    ("extra_fen", "另计的附加费（分）", 200),
    ("remaining_fen", "可用剩余预算（分）", 3000),
    ("price_per_km_fen", "按公里计演示单价（分）", 250),
    ("distance_m", "用户给定计价距离（米）", 4500),
    ("free_m", "起步价已含里程（米）", 2000),
    ("base_charge_fen", "起步费用（分）", 1300),
    ("voucher_fen", "本地优惠券面额（分）", 500),
    ("threshold_fen", "使用优惠的最低费用（分）", 1000),
    ("max_minutes", "地面时间预算（分钟）", 40),
    ("max_exposed_m", "可接受露天步行距离（米）", 200),
    ("count", "筛选结果数或车辆数", 1),
    ("denominator", "成本分配的基数", 1),
]:
    f(k, "integer", desc, n, minimum=0)
for k, desc, n in [
    ("passengers", "同行总人数", 2),
    ("speed_mpm", "估算步行速度（米/分钟）", 70),
    ("leg_no", "从 1 开始的路段编号", 2),
    ("ttl_minutes", "本次地图估价的有效分钟", 10),
]:
    f(k, "integer", desc, n, minimum=1, maximum=1440)
f("delta_minutes", "integer", "有符号时间差，负值表示提前或不足，按当前用途解释", 10)
f("delta_fen", "integer", "有符号预算或金额差，单位分", 300)
f("percent", "integer", "整百分数，具体分母见工具用途", 10, minimum=0)
f("cost_per_minute_fen", "integer", "每节省一分钟的增量费用，向上取整到分", 200, minimum=0)
f("extra_minutes", "integer", "额外占用的分钟数", 5, minimum=0)
for k, desc in [
    ("matches", "本次业务条件是否成立"),
    ("connected", "地图服务是否已关联"),
    ("on_time", "最终抵达是否不晚于截止"),
    ("within_budget", "预计总价是否在预算内"),
]:
    f(k, "boolean", desc, True)
for k, desc, typ, sample in [
    ("items", "路线摘要，包含 route_ref、label、transfer_minutes、transfer_fen", "object", []),
    (
        "legs",
        "路段记录：from_place、destination、method、minutes、fare_fen、walk_m、stairs、exposed_m",
        "object",
        [],
    ),
    ("route_refs", "需比较的本地路线编号列表", "string", [RAIL, "rail.taxi", "rail.walk"]),
    ("points", "按行程先后排列的公开点位名", "string", []),
    ("methods", "包含的交通方式名称", "string", []),
    ("modes", "铁航到达方式 rail 或 air", "string", []),
    ("reasons", "导致不可行的具体原因", "string", []),
    ("steps", "时刻表条目，含起止点、start_at、end_at", "object", []),
]:
    f(k, "array", desc, sample, items={"type": typ})


def rows_schema(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


F["items"][0]["items"] = rows_schema(
    {k: F[k][0] for k in ("route_ref", "label", "transfer_minutes", "transfer_fen")}
)
leg_properties = {k: F[k][0] for k in ("from_place", "destination", "method", "walk_m", "stairs")}
leg_properties.update(
    {
        "minutes": {"type": "integer", "description": "该段标称耗时（分钟）", "minimum": 0},
        "fare_fen": {"type": "integer", "description": "该段标称估价（分）", "minimum": 0},
        "exposed_m": {"type": "integer", "description": "该段露天步行距离（米）", "minimum": 0},
    }
)
F["legs"][0]["items"] = rows_schema(leg_properties)
F["steps"][0]["items"] = rows_schema(
    {
        **{k: F[k][0] for k in ("from_place", "destination")},
        "start_at": {"type": "string", "format": "date-time", "description": "本段起点时刻（带时区）"},
        "end_at": {"type": "string", "format": "date-time", "description": "本段终点时刻（带时区）"},
    }
)

PERMISSION = "只查本地公开枢纽和会场样例，不采集本人轨迹、实名和精确住址。接驳费为估算，票款和其他资金动作仍走原银行确认。"
FALLBACK = (
    "点位或路线未收录则让用户选择公开点或手填接驳；地图断联只展示班次和票面价，到会场耗时、费用标为未知。"
)
SOURCES = [
    "app/scenes/travel.py:_SERVICES",
    "app/scenes/travel.py:_offers",
    "app/mcp_catalog/geo_fixtures.py:ROUTES",
]
m = register(TOOLS, "map", F, SOURCES, PERMISSION, FALLBACK)


def candidates(keys):
    for k in keys:
        get(k)
    return list(dict.fromkeys(keys))


def leg_at(ref, index):
    legs = get(ref)["legs"]
    if not 1 <= index <= len(legs):
        raise ValueError(f"该路线仅有 {len(legs)} 个路段")
    return legs[index - 1]


def tide(ref, at):
    return shift(at, total(ref, "minutes"))


def group_cost(ref, n):
    r = get(ref)
    return total(ref, "fare_fen") * ((n + r["capacity"] - 1) // r["capacity"] if r["vehicle_fare"] else n)


def resolve(name):
    aliases = {"会场": VENUE, "杭州会议会场": VENUE, "铁路到站": HUBS["rail"], "航空到站": HUBS["air"]}
    found = aliases.get(name, name)
    if city_name(found) in CITIES:
        return city_name(found) + "会场"
    if any(found in points(ref) for ref in (*ROUTES, *CITY_ROUTES)):
        return found
    raise ValueError("没有该公开点位，请从点位清单选择；不需要填写私人地址")


# 公开点位、起终点与路线目录（15）。
m(
    "venue_estimate",
    "估算抵达会场的末段接驳",
    "依据抵达方式和公开会场取标准接驳，在到站时刻上增加耗时，给出接驳费。",
    "高铁一点到站，去杭州会场要多久、多少钱？",
    "transfer_minutes transfer_fen door_arrival",
    lambda mode, destination, arrive_at: estimate(mode, destination, arrive_at),
    "transfer_minutes 和 transfer_fen 传出行比较，door_arrival 与会议 arrive_by 对照。",
)
m(
    "route_options",
    "查抵达方式可选路线",
    "列出从同类枢纽到会场的标准及替代接驳。",
    "火车站除了标准接驳还有什么走法？",
    "items",
    lambda mode: [summary(k) for k in refs(mode)],
    "选择 items[].route_ref 查询路段。",
)
m(
    "route_labels",
    "读取路线身份与计价口径",
    "说明路线的中文名称、到达方式以及按人或整车计费。",
    "我保存的这条接驳叫什么，按什么收费？",
    "label mode basis",
    lambda route_ref: (
        get(route_ref)["label"],
        get(route_ref)["mode"],
        "整车" if get(route_ref)["vehicle_fare"] else "按人",
    ),
    "basis 决定同行人费用如何分摊。",
)
m(
    "resolve_place",
    "解析公开点位简称",
    "把界面简称解析为可用于路线查询的规范公开点位。",
    "会场这个简称对应哪个地方？",
    "destination_ref",
    lambda identifier: resolve(identifier),
    "结果若为杭州会场，可传 map.venue_estimate.destination。",
)
m(
    "route_endpoints",
    "提取路线两端",
    "从首尾路段获取本次接驳的起点和最终目的地。",
    "这段接驳从哪里到哪里？",
    "from_place destination",
    lambda route_ref: (points(route_ref)[0], points(route_ref)[-1]),
    "与出行 offer 的到达枢纽及会议目的地核对。",
)
m(
    "hub_for_mode",
    "确认铁航抵达枢纽",
    "将票方方式转换成 A14 的本站或机场公开引用。",
    "航空候选该从哪个枢纽开始算？",
    "from_place",
    lambda mode: HUBS[mode],
    "将 from_place 传 map.routes_from_point。",
)
m(
    "routes_from_point",
    "按起点反查路线",
    "检索全部以指定公开点位为起点的接驳方案。",
    "从这个客运站出发有哪几条接驳？",
    "items",
    lambda from_place: [summary(k) for k in ROUTES if points(k)[0] == resolve(from_place)],
    "选取 items[].route_ref 继续估价。",
)
m(
    "waypoint_sequence",
    "读出沿途点位顺序",
    "按路线起点、逐段终点列出点位顺序。",
    "我沿途会经过哪些地方？",
    "points",
    lambda route_ref: points(route_ref),
    "把 points 中任一点交给 map.waypoint_eta。",
)
m(
    "routes_via",
    "按经停点找路线",
    "找经过指定点位的全部样例路线，用于约定公共会合点。",
    "哪些接驳会经过会场西门？",
    "items",
    lambda waypoint: [summary(k) for k in ROUTES if resolve(waypoint) in points(k)],
    "候选的 route_ref 传给时间或费率比较。",
)
m(
    "segment_list",
    "查看接驳逐段明细",
    "按实际行走顺序展开交通方式、费用、里程与分钟。",
    "把车站到会场这段拆开给我看。",
    "legs",
    lambda route_ref: get(route_ref)["legs"],
    "从 legs 选择 leg_no 查询单段。",
)
m(
    "leg_detail",
    "按段号读取单段",
    "按从 1 起的序号精确定位路线中的某个路段。",
    "第二段要从哪儿上车、坐多久？",
    "from_place destination method duration_minutes transfer_fen",
    lambda route_ref, leg_no: tuple(
        leg_at(route_ref, leg_no)[k] for k in ("from_place", "destination", "method", "minutes", "fare_fen")
    ),
    "将到达 destination 用作下一路段起点。",
)
m(
    "subroute",
    "截取两公开点之间的路线",
    "校验沿途前后顺序，返回两个点之间的连续路段。",
    "从车站到会场西门这一段怎么走？",
    "legs",
    lambda route_ref, from_place, waypoint: section(route_ref, from_place, waypoint),
    "用 legs 合计阶段耗时与费用。",
)
m(
    "mode_inventory",
    "提取乘行方式组合",
    "去重后按出现顺序列出步行、接驳车等方式。",
    "这条路线涉及哪几种交通方式？",
    "methods",
    lambda route_ref: list(dict.fromkeys(s["method"] for s in get(route_ref)["legs"])),
    "用 methods 判断是否满足本人交通偏好。",
)
m(
    "interchange_points",
    "定位交通方式切换点",
    "只返回前后路段交通方式不同的换乘或上下车点。",
    "哪里需要从走路改坐车，或换车？",
    "points",
    lambda route_ref: changes(route_ref),
    "points 供行程卡设置分段提示。",
)
m(
    "method_filter",
    "按指定交通方式筛路线",
    "只保留含指定乘行方式的同一枢纽候选。",
    "机场出发哪些路线能坐地铁？",
    "items",
    lambda mode, method: [
        summary(k) for k in refs(mode) if any(s["method"] == method for s in get(k)["legs"])
    ],
    "用候选 route_ref 进一步检验截止。",
    sample={"mode": "air", "method": "地铁"},
)


def estimate(mode, dest, at):
    key = standard(mode, dest)
    return total(key, "minutes"), total(key, "fare_fen"), tide(key, at)


# 时间推演与时刻表（16）。
def timetable(ref, start):
    current = instant(start).isoformat()
    rows = []
    for s in get(ref)["legs"]:
        end = shift(current, s["minutes"])
        rows.append(
            dict(from_place=s["from_place"], destination=s["destination"], start_at=current, end_at=end)
        )
        current = end
    return rows


def next_dispatch(ref, when):
    dt = instant(when)
    r = get(ref)
    start = datetime.combine(dt.date(), time.fromisoformat(r["opens"]), TZ)
    end = (
        start.replace(hour=0, minute=0) + timedelta(days=1)
        if r["closes"] == "24:00"
        else datetime.combine(dt.date(), time.fromisoformat(r["closes"]), TZ)
    )
    headway = r["headway"]
    if headway and dt > start:
        freq = headway * 60
        from math import ceil

        start += timedelta(seconds=ceil((dt - start).total_seconds() / freq) * freq)
    elif not headway:
        start = max(start, dt)
    if start >= end:
        start = datetime.combine(dt.date() + timedelta(days=1), time.fromisoformat(r["opens"]), TZ)
    return start.isoformat()


m(
    "door_eta",
    "推算所选路线到场时刻",
    "按所选路线逐段总分钟相加，输出以到站为起点的会场到达时刻。",
    "改坐出租预计几点到会场？",
    "door_arrival",
    lambda route_ref, arrive_at: tide(route_ref, arrive_at),
    "door_arrival 可交给 calendar.arrival_margin。",
    sample={"route_ref": "rail.taxi"},
)
m(
    "terminal_latest",
    "倒排最晚到站时间",
    "从必须到会场时刻反扣路线总耗时。",
    "要两点到会场，我最迟几点到站？",
    "ready_at",
    lambda route_ref, arrive_by: shift(arrive_by, -total(route_ref, "minutes")),
    "将 ready_at 与班次 arrive_at 比较。",
)
m(
    "waypoint_eta",
    "推算途中会合点时刻",
    "合计到指定点之前的路段时间，估计经过该点的时刻。",
    "我几点会到会场西门和同事碰面？",
    "checkpoint_at",
    lambda route_ref, arrive_at, waypoint: shift(
        arrive_at, sum(s["minutes"] for s in get(route_ref)["legs"][: via(route_ref, waypoint)])
    ),
    "将 checkpoint_at 与公开会合点一起展示。",
)
m(
    "segment_schedule",
    "生成接驳逐段时刻表",
    "从班次到站时刻递推每段的实际计划起止时刻。",
    "能把整段接驳按时间排成表吗？",
    "steps",
    lambda route_ref, arrive_at: timetable(route_ref, arrive_at),
    "用 steps[].end_at 预览分段提醒。",
)
m(
    "time_after_delay",
    "叠加票务晚点影响",
    "在原班次到达时间上叠加已知延误，再计算会场到达时间。",
    "高铁晚点八分钟，几点还能到会场？",
    "door_arrival",
    lambda route_ref, arrive_at, delay_minutes: tide(route_ref, shift(arrive_at, delay_minutes)),
    "door_arrival 回填出行计划并重新比对会议截止。",
)
m(
    "sign_in_finish",
    "加入现场签到时间",
    "在会场到达时间基础上加签到所需分钟，得到可进入会议的时间。",
    "到会场以后还要十分钟签到，几点能坐下？",
    "ready_at",
    lambda door_arrival, buffer_minutes: shift(door_arrival, buffer_minutes),
    "以 ready_at 替代裸到达时刻比对开会时间。",
)
m(
    "slack_minutes",
    "计算到会时间余量",
    "用会议截止减地图预计到场，负值表示预计迟到。",
    "这条路线留给我的时间够不够？",
    "delta_minutes",
    lambda route_ref, arrive_at, arrive_by: minutes(tide(route_ref, arrive_at), arrive_by),
    "按 delta_minutes 标记准点或迟到。",
)
m(
    "max_delay",
    "测算可容忍晚点",
    "计算在保留签到缓冲后，接驳前最多还能容忍多少晚点分钟。",
    "想留十分钟签到，火车最多能晚多久？",
    "duration_minutes",
    lambda route_ref, arrive_at, arrive_by, buffer_minutes: max(
        0, minutes(tide(route_ref, arrive_at), arrive_by) - buffer_minutes
    ),
    "比较上游最新 delay_minutes，超出即重新挑选。",
)
m(
    "arrival_range",
    "估算接驳到场区间",
    "在路线标称耗时上加入本地不确定时间上下界。",
    "路况有波动，最早最晚几点到？",
    "earliest_at latest_at",
    lambda route_ref, arrive_at: (
        shift(tide(route_ref, arrive_at), get(route_ref)["min_delay"]),
        shift(tide(route_ref, arrive_at), get(route_ref)["max_delay"]),
    ),
    "latest_at 可用于保守到会评估。",
)
m(
    "walking_time",
    "分离步行耗时",
    "只合计步行路段的分钟数，排除车内乘行。",
    "这条路实际上要走几分钟？",
    "walking_minutes",
    lambda route_ref: sum(s["minutes"] for s in get(route_ref)["legs"] if s["method"] == "步行"),
    "用 walking_minutes 与体力偏好核对。",
)
m(
    "in_vehicle_time",
    "计算车内乘行时间",
    "仅合计非步行路段分钟，不含站内步行和会场步行。",
    "我一共坐车多久？",
    "duration_minutes",
    lambda route_ref: sum(s["minutes"] for s in get(route_ref)["legs"] if s["method"] != "步行"),
    "duration_minutes 可在时间分解卡单独展示。",
)
m(
    "pace_adjustment",
    "按本人步速重算耗时",
    "将夹具步行分钟换成以实际米数和本人步速推得的分钟，保留车内时间。",
    "我每分钟走五十米，整段要多久？",
    "transfer_minutes",
    lambda route_ref, speed_mpm: sum(
        (s["walk_m"] + speed_mpm - 1) // speed_mpm if s["method"] == "步行" else s["minutes"]
        for s in get(route_ref)["legs"]
    ),
    "将 transfer_minutes 和 arrive_at 传出行计算门到门时间。",
)
m(
    "service_hours",
    "查询接驳服务时段",
    "读取路线的首末服务时刻及演示班距。",
    "机场这条接驳几点有车？多久一班？",
    "opens closes headway_minutes",
    lambda route_ref: tuple(get(route_ref)[k] for k in ("opens", "closes", "headway")),
    "用 opens、closes 和 headway_minutes 解释服务频次。",
)
m(
    "next_departure",
    "查抵达后的下一班接驳",
    "从服务开始按固定班距向上对齐；末班后取次日首班。",
    "我这个点下车，下一班接驳几点走？",
    "depart_at",
    lambda route_ref, arrive_at: next_dispatch(route_ref, arrive_at),
    "depart_at 可用于估算接驳等待。",
)
m(
    "waiting_time",
    "计算班距等待",
    "把上车点准备时刻和下一次接驳发车时刻相减。",
    "如果提前到接驳点，要等几分钟？",
    "duration_minutes",
    lambda route_ref, ready_at: minutes(ready_at, next_dispatch(route_ref, ready_at)),
    "将 duration_minutes 另列为班距等待情景。",
)
m(
    "whole_trip_duration",
    "求去程门到门时长",
    "比较交通班次出发与地图最终到会场，得含干线和末段的分钟数。",
    "从上高铁到进会场一共要多久？",
    "duration_minutes",
    lambda route_ref, depart_at, arrive_at: trip_duration(depart_at, arrive_at, route_ref),
    "duration_minutes 可用于铁航时间对比。",
)


def trip_duration(depart, arrive, ref):
    if instant(arrive) < instant(depart):
        raise ValueError("班次到达不得早于出发")
    return minutes(depart, tide(ref, arrive))


# 接驳费用、预算与分摊（15）。
m(
    "ticket_plus_transfer",
    "合并票价与末段估价",
    "按 A14 将班次票面价和标准单人接驳费用相加，用作行程预算比较。",
    "高铁票三百三十八，加接驳后总共多少？",
    "estimated_total_fen",
    lambda route_ref, base_fen: base_fen + total(route_ref, "fare_fen"),
    "estimated_total_fen 仅用于筛预算，出票仍只引用票方 base_fen。",
)
m(
    "estimate_breakdown",
    "拆分别扣票款与估算接驳",
    "将票款、接驳估价和全程估价并列展示，以便解释 A17 的差异。",
    "银行卡扣的是三百三十八还是三百五十？",
    "base_fen transfer_fen estimated_total_fen",
    lambda route_ref, base_fen: (
        base_fen,
        total(route_ref, "fare_fen"),
        base_fen + total(route_ref, "fare_fen"),
    ),
    "只由出行正式报价发起原银行确认；transfer_fen 留在估价栏。",
)
m(
    "budget_residue",
    "测算全程预算余量",
    "将票款、所选路线接驳费从预算中扣除，保留超支的负数。",
    "按目前方案我的预算还剩多少？",
    "delta_fen",
    lambda route_ref, budget_fen, base_fen: budget_fen - base_fen - total(route_ref, "fare_fen"),
    "负 delta_fen 用于提示超支金额。",
)
m(
    "ticket_price_cap",
    "反推可选票价上限",
    "从预算中为地面接驳先留出估算费用，计算最多可花的票款。",
    "给接驳留好钱，票价最多选多少？",
    "remaining_fen matches",
    lambda route_ref, budget_fen: (
        max(0, budget_fen - total(route_ref, "fare_fen")),
        budget_fen >= total(route_ref, "fare_fen"),
    ),
    "matches 为真时以 remaining_fen 筛票方 base_fen。",
)
m(
    "transfer_allowance",
    "确定接驳可用预算",
    "从整笔预算先保留已选票方报价，其余用于地面接驳。",
    "票价定了以后，地面交通能用多少钱？",
    "remaining_fen matches",
    lambda budget_fen, base_fen: (max(0, budget_fen - base_fen), base_fen <= budget_fen),
    "以 remaining_fen 传 map.fare_limit_filter.limit_fen。",
)
m(
    "fare_limit_filter",
    "按接驳单项限额找路线",
    "仅根据接驳费上限列出本人可选的同枢纽方案。",
    "从车站到会场有哪些接驳不超过二十元？",
    "items",
    lambda mode, limit_fen: [summary(k) for k in refs(mode) if total(k, "fare_fen") <= limit_fen],
    "把 items[].route_ref 交给耗时比较。",
)
m(
    "party_fare",
    "按人数估算同行总接驳费",
    "固定班车按人计费；整车路线按座位容量向上取整车数计费。",
    "我们五个人从机场一起打车接驳要估多少？",
    "estimated_total_fen",
    lambda route_ref, passengers: group_cost(route_ref, passengers),
    "以 estimated_total_fen 对照团队预算。",
    sample={"route_ref": "air.taxi", "passengers": 5},
)
m(
    "per_person_share",
    "均分团队接驳费",
    "计算团队总地面费用后按参加人数平均分摊，向上取整至分。",
    "这趟车每人分摊大约多少？",
    "per_person_fen",
    lambda route_ref, passengers: (group_cost(route_ref, passengers) + passengers - 1) // passengers,
    "把 per_person_fen 标注为预计人均，无代付权限。",
)
m(
    "ticket_party_total",
    "估算团体门到门预算",
    "将每人的交通票面价乘人数，加入按路线规则计费的团体接驳。",
    "全组三个人连票带车的预算是多少？",
    "estimated_total_fen",
    lambda route_ref, base_fen, passengers: base_fen * passengers + group_cost(route_ref, passengers),
    "estimated_total_fen 用于团体预算；正式出票逐乘客核价。",
)
m(
    "fare_components",
    "找出单独计费的路段",
    "逐项列出有明确费用的路段，排除免费步行。",
    "转乘的时候哪几段要花钱？",
    "legs",
    lambda route_ref: [s for s in get(route_ref)["legs"] if s["fare_fen"] > 0],
    "根据 legs[].fare_fen 解释费用来源。",
)
m(
    "surcharge_scenario",
    "加入给定附加费试算",
    "在单人接驳估价上加用户给定的附加费，保留原路线基价。",
    "如果再加两元行李费，总接驳估多少？",
    "transfer_fen estimated_total_fen",
    lambda route_ref, extra_fen: (total(route_ref, "fare_fen"), total(route_ref, "fare_fen") + extra_fen),
    "预计附加费仅在此情景展示，实际报价由服务方复核。",
)
m(
    "voucher_scenario",
    "推演接驳优惠效果",
    "满足门槛才应用模拟券，优惠不超过接驳原价。",
    "满十减五的券能用吗，用后多少钱？",
    "matches saved_fen transfer_fen",
    lambda route_ref, threshold_fen, voucher_fen: voucher(route_ref, threshold_fen, voucher_fen),
    "transfer_fen 为试算净额，仅供比较，不核销优惠。",
)
m(
    "metered_fare",
    "试算里程计价",
    "起步费包含指定里程，超出后按每千米单价按米计费并向上取整到分。",
    "四点五公里，按这个起步价算要多少钱？",
    "transfer_fen",
    lambda distance_m, free_m, base_charge_fen, price_per_km_fen: base_charge_fen
    + (max(0, distance_m - free_m) * price_per_km_fen + 999) // 1000,
    "transfer_fen 可作为自填接驳估算，显示来源。",
)
m(
    "transfer_share",
    "计算接驳占全程成本比例",
    "用接驳费除以票面价与接驳费之和，以整百分数展示；总价为零时返回零。",
    "地面交通大概占整趟预算的几成？",
    "percent",
    lambda route_ref, base_fen: round(
        100 * total(route_ref, "fare_fen") / (base_fen + total(route_ref, "fare_fen"))
    )
    if base_fen + total(route_ref, "fare_fen")
    else 0,
    "percent 用于成本分布说明。",
)
m(
    "time_price_tradeoff",
    "计量节省每分钟的增量成本",
    "比较两条路线，只有第二条更快且不更便宜时计算每省一分钟的增量分。",
    "从接驳改打车，每省一分钟多花多少钱？",
    "extra_fen duration_minutes cost_per_minute_fen",
    lambda route_ref, other_ref: tradeoff(route_ref, other_ref),
    "extra_fen 为新增费用，duration_minutes 为节省分钟，cost_per_minute_fen 为每省一分钟的增量费用。",
)


def voucher(ref, threshold, coupon):
    cost = total(ref, "fare_fen")
    saved = min(cost, coupon) if cost >= threshold else 0
    return cost >= threshold, saved, cost - saved


def tradeoff(a, b):
    delta = total(b, "fare_fen") - total(a, "fare_fen")
    saved = total(a, "minutes") - total(b, "minutes")
    if saved <= 0 or delta < 0:
        raise ValueError("请将更快且费用不低的路线作为第二候选")
    return delta, saved, (delta + saved - 1) // saved


# 步行、无障碍、行李与履约条件（15）。
m(
    "walk_distance",
    "核算全程步行距离",
    "仅合计本人从枢纽到目的地需要实际步行的米数。",
    "这条路线从头到尾要走多少米？",
    "walk_m",
    lambda route_ref: total(route_ref, "walk_m"),
    "walk_m 可与 max_walk_m 比较。",
)
m(
    "longest_walk_leg",
    "定位最长连续步行段",
    "在各步行路段中挑出里程最长的一段，便于提前安排协助。",
    "哪一段路走得最远？",
    "legs",
    lambda route_ref: sorted([s for s in get(route_ref)["legs"] if s["walk_m"]], key=lambda s: -s["walk_m"])[
        :1
    ],
    "显示 legs[0] 的起终点和米数。",
)
m(
    "walk_limit_filter",
    "筛选低步行量方案",
    "按本人可接受步行总米数筛选同一抵达枢纽的路线。",
    "不想走超过八百米，怎么接驳？",
    "items",
    lambda mode, max_walk_m: [summary(k) for k in refs(mode) if total(k, "walk_m") <= max_walk_m],
    "选择 items[].route_ref 后核对班次与费用。",
)
m(
    "stairs_report",
    "定位需要上下楼梯的路段",
    "只返回样例中标记有楼梯的路段及段数。",
    "拖箱子的话，哪些段会遇到楼梯？",
    "legs",
    lambda route_ref: [s for s in get(route_ref)["legs"] if s["stairs"]],
    "用 legs[].stairs 说明楼梯所在位置。",
)
m(
    "step_access_filter",
    "按楼梯容忍度筛选",
    "要求楼梯段数不大于限制，传零可筛全程无楼梯样例。",
    "给我一条不用走楼梯的路线。",
    "items",
    lambda mode, stairs_limit: [summary(k) for k in refs(mode) if total(k, "stairs") <= stairs_limit],
    "将候选 route_ref 再按步行米数排序。",
)
m(
    "rain_exposure",
    "核对雨天露天距离",
    "只累计未遮蔽的步行距离，并与用户可接受的露天上限比较。",
    "下雨了，我最多能接受露天走两百米。",
    "distance_m matches",
    lambda route_ref, max_exposed_m: (
        total(route_ref, "exposed_m"),
        total(route_ref, "exposed_m") <= max_exposed_m,
    ),
    "matches 为假时改查其它接驳路线。",
)
m(
    "weather_alternatives",
    "雨天找遮蔽较多的路线",
    "在相同抵达方式下按露天步行距离从短到长排列。",
    "下雨的话哪条路线最少淋雨？",
    "items",
    lambda mode: [summary(k) for k in sorted(refs(mode), key=lambda k: total(k, "exposed_m"))],
    "候选列表越靠前露天步行越少。",
)
m(
    "luggage_gate",
    "核对大件行李适配",
    "将每位旅客的行李件数与所选路线本地演示限额比较。",
    "每个人带两件大箱子，这趟接驳适合吗？",
    "matches count",
    lambda route_ref, pieces: (pieces <= get(route_ref)["luggage"], get(route_ref)["luggage"]),
    "count 为该路线每人件数上限，超限换路线。",
)
m(
    "vehicle_count",
    "估算同行所需运力",
    "根据本人团队人数与车辆样例容量求车辆或班次占用批数，纯步行返回零。",
    "十个人一起走，需要几辆车？",
    "capacity count",
    lambda route_ref, passengers: (
        get(route_ref)["capacity"],
        (passengers + get(route_ref)["capacity"] - 1) // get(route_ref)["capacity"]
        if ride_count(route_ref)
        else 0,
    ),
    "count 用于说明是否需分车，不实际叫车。",
)
m(
    "same_vehicle_gate",
    "判断团队能否同批乘行",
    "对有乘行路段的路线检查一班示例容量是否能容纳整个团队。",
    "我们这么多人能坐同一辆车吗？",
    "matches",
    lambda route_ref, passengers: ride_count(route_ref) > 0 and passengers <= get(route_ref)["capacity"],
    "matches 为假时提示分批或选择更大容量。",
)
m(
    "transfer_count",
    "统计乘车换乘次数",
    "统计乘车段之间的切换，首末步行不计为换乘。",
    "坐车中途要换几次车？",
    "transfers",
    lambda route_ref: max(0, ride_count(route_ref) - 1),
    "transfers 传入用户偏好核对。",
)
m(
    "direct_only",
    "查找一程直达车",
    "筛选恰有一段乘车的方案，允许车前车后步行。",
    "有没有坐一辆车就能到的路线？",
    "items",
    lambda mode: [summary(k) for k in refs(mode) if ride_count(k) == 1],
    "按 items[].route_ref 展示上车点与下车点。",
)
m(
    "transfer_limit_filter",
    "按换乘上限选路线",
    "保留乘车间换乘数不超过用户设定的候选。",
    "我最多接受换一次车。",
    "items",
    lambda mode, max_transfers: [
        summary(k) for k in refs(mode) if max(0, ride_count(k) - 1) <= max_transfers
    ],
    "从候选中再选时间费用合适者。",
)
m(
    "last_walk",
    "核对进会场的最后步行",
    "读最后一段步行的入口、步行米数和时间；末段非步行时返回空。",
    "到会场门口以后，还要走多久？",
    "legs",
    lambda route_ref: [get(route_ref)["legs"][-1]] if get(route_ref)["legs"][-1]["method"] == "步行" else [],
    "把末段 destination、minutes 用于会场到达说明。",
)
m(
    "barrier_summary",
    "组装行动便利性说明",
    "汇总样例楼梯、步行和乘车换乘指标，让用户一起核对行动负担。",
    "带长辈走这条路线，需要考虑哪些行动负担？",
    "stairs walk_m transfers",
    lambda route_ref: (
        total(route_ref, "stairs"),
        total(route_ref, "walk_m"),
        max(0, ride_count(route_ref) - 1),
    ),
    "以 stairs、walk_m、transfers 分项展示，用于用户自主选择。",
)


# 按时间、费用与需求选择路线（12）。
def rank(keys, criterion):
    metrics = {"time": "minutes", "fee": "fare_fen", "walk": "walk_m", "stairs": "stairs"}
    if criterion not in metrics:
        raise ValueError("criterion 可选 time、fee、walk、stairs")
    return sorted(candidates(keys), key=lambda k: (total(k, metrics[criterion]), k))


def fit(k, arrive, deadline, budget, base):
    return instant(tide(k, arrive)) <= instant(deadline), base + total(k, "fare_fen") <= budget


def pareto(keys):
    keys = candidates(keys)

    def dominates(left, right):
        a = (total(left, "minutes"), total(left, "fare_fen"))
        b = (total(right, "minutes"), total(right, "fare_fen"))
        return a != b and a[0] <= b[0] and a[1] <= b[1]

    return [k for k in keys if not any(dominates(other, k) for other in keys)]


m(
    "rank_routes",
    "按指定指标排路线",
    "对一组明确的接驳路线按时间、费用、步行或楼梯排序，同值以引用排序。",
    "这几条路按用时从短到长排一下。",
    "route_refs",
    lambda route_refs, criterion: rank(route_refs, criterion),
    "按 route_refs 顺序呈现候选卡。",
)
m(
    "pareto_routes",
    "保留时间费用非劣路线",
    "剔除同时不比另一条便宜、也不比其快且至少一项严格较差的路线。",
    "哪些路线真正在时间和费用上各有优势？",
    "route_refs",
    lambda route_refs: pareto(route_refs),
    "在返回的 route_refs 中请用户选择偏好。",
)
m(
    "cheapest_on_time",
    "找按时到会的最低费路线",
    "先核对同枢纽路线能否赶上会议，合格者取单人接驳费最低者。",
    "保证准点的前提下，哪条路最省钱？",
    "items",
    lambda mode, arrive_at, arrive_by: [
        summary(k)
        for k in rank([k for k in refs(mode) if instant(tide(k, arrive_at)) <= instant(arrive_by)], "fee")
    ][:1],
    "空结果时提示放宽截止或换班次。",
)
m(
    "fastest_in_budget",
    "找费用上限内最快接驳",
    "剔除超过接驳单项限额的路线，再取标称时间最短者。",
    "接驳二十元以内最快怎么走？",
    "items",
    lambda mode, limit_fen: [
        summary(k) for k in rank([k for k in refs(mode) if total(k, "fare_fen") <= limit_fen], "time")
    ][:1],
    "把选中的 route_ref 与 arrive_at 传 map.door_eta。",
)
m(
    "deadline_budget_gate",
    "同时验证到会和全程预算",
    "分别计算到场是否准时、票价加末段是否在预算内，保留两个独立结论。",
    "按目前班次是来得及还是只够预算？",
    "on_time within_budget",
    lambda route_ref, arrive_at, arrive_by, budget_fen, base_fen: fit(
        route_ref, arrive_at, arrive_by, budget_fen, base_fen
    ),
    "两个布尔值交回出行卡，以便分别解释。",
)
m(
    "failure_reasons",
    "解释路线落选原因",
    "并行比较截止、票价加末段预算和步行上限，列出所有不符合条件。",
    "为什么这个班次的接驳方案被排除了？",
    "reasons",
    lambda route_ref, arrive_at, arrive_by, base_fen, budget_fen, max_walk_m: [
        msg
        for flag, msg in zip(
            (
                *fit(route_ref, arrive_at, arrive_by, budget_fen, base_fen),
                total(route_ref, "walk_m") <= max_walk_m,
            ),
            ("预计迟到", "全程费用超预算", "步行超上限"),
        )
        if not flag
    ],
    "按 reasons 告知用户可调整哪项限制。",
)
m(
    "compare_two",
    "比较两条接驳的时间差和价差",
    "计算第二条减第一条的分钟、费用差，保留差值方向。",
    "改走出租到底快多少、贵多少？",
    "delta_minutes delta_fen",
    lambda route_ref, other_ref: (
        total(other_ref, "minutes") - total(route_ref, "minutes"),
        total(other_ref, "fare_fen") - total(route_ref, "fare_fen"),
    ),
    "将差值与两条路线号并列展示。",
)
m(
    "deadline_shift",
    "验证会议延期影响",
    "把截止向后移动指定分钟，比较原截止与新截止下同一路线的结论。",
    "会议如果晚半小时，航空接驳能赶上吗？",
    "matches on_time arrive_by",
    lambda route_ref, arrive_at, arrive_by, buffer_minutes: (
        instant(tide(route_ref, arrive_at)) <= instant(arrive_by),
        instant(tide(route_ref, arrive_at)) <= instant(shift(arrive_by, buffer_minutes)),
        shift(arrive_by, buffer_minutes),
    ),
    "matches 表示原截止能否准时，on_time 表示新截止；先由用户确认修改行程。",
    sample={"route_ref": AIR, "arrive_at": DAY + "13:10:00+08:00", "buffer_minutes": 30},
)
m(
    "robust_arrival",
    "核对保守到会条件",
    "按夹具的最大波动而非标称时长评估最迟抵达与会议截止。",
    "按最慢的情况还能赶上吗？",
    "latest_at on_time",
    lambda route_ref, arrive_at, arrive_by: (
        shift(tide(route_ref, arrive_at), get(route_ref)["max_delay"]),
        instant(shift(tide(route_ref, arrive_at), get(route_ref)["max_delay"])) <= instant(arrive_by),
    ),
    "将 latest_at 作为保守方案说明。",
)
m(
    "duration_limit",
    "筛选短接驳候选",
    "只保留标称接驳时间在给定分钟预算内的同枢纽路线。",
    "我只想在地面交通上花四十分钟以内。",
    "items",
    lambda mode, max_minutes: [summary(k) for k in refs(mode) if total(k, "minutes") <= max_minutes],
    "保留 items[].route_ref 可再核对票价和到会条件。",
)
m(
    "common_points",
    "找两条路线共同停靠点",
    "按第一条路线的经过顺序返回与第二条路线共有的点位。",
    "同事走另一条路，我们在哪些地方都能经过？",
    "points",
    lambda route_ref, other_ref: [p for p in points(route_ref) if p in points(other_ref)],
    "选定 points 成员再分别推算会合时刻。",
)
m(
    "alternate_after_closure",
    "避开临时关闭点位重选",
    "在同枢纽全部样例中排除会经过用户指定关闭点位的路线。",
    "会场西门关闭，还有其他接驳走法吗？",
    "items",
    lambda mode, waypoint: [summary(k) for k in refs(mode) if resolve(waypoint) not in points(k)],
    "从剩余 items 中选择后重新估价。",
)


# 本地估算快照、有效期、关联和回退（12）。
FIXTURE_VERSION = "transfer-demo-v1"


def fingerprint(ref, arrive, issued, ttl):
    get(ref)
    canonical = "|".join(
        (FIXTURE_VERSION, ref, instant(arrive).isoformat(), instant(issued).isoformat(), str(ttl))
    )
    return "map-" + sha256(canonical.encode()).hexdigest()[:20]


def freshness(now, issued, expiry):
    now, start, end = instant(now), instant(issued), instant(expiry)
    if end <= start:
        raise ValueError("估算到期时刻应晚于生成时刻")
    return "尚未生效" if now < start else ("有效" if now < end else "已过期")


m(
    "estimate_snapshot",
    "生成接驳试算快照",
    "把所选路线、到站时刻、夹具版本和估价时点绑定为可重算引用，附有效期。",
    "把这次接驳预算固定成带时间的预览。",
    "quote_ref version expires_at transfer_minutes transfer_fen",
    lambda route_ref, arrive_at, issued_at, ttl_minutes: (
        fingerprint(route_ref, arrive_at, issued_at, ttl_minutes),
        FIXTURE_VERSION,
        shift(issued_at, ttl_minutes),
        total(route_ref, "minutes"),
        total(route_ref, "fare_fen"),
    ),
    "保存 quote_ref、version、expires_at 供同次比较复核；不可用于付款。",
)
m(
    "estimate_validity",
    "检查估算当前有效性",
    "以演示时钟检查生成和失效边界：到期时刻起不再有效。",
    "这份接驳估算现在还能用于比较吗？",
    "status",
    lambda as_of, issued_at, expires_at: freshness(as_of, issued_at, expires_at),
    "若 status 为已过期，重新生成地图试算。",
)
m(
    "validity_remaining",
    "计算估算剩余有效分钟",
    "用到期时刻减当前演示时刻，过期以后显示零。",
    "还剩几分钟需要刷新这次估算？",
    "duration_minutes",
    lambda as_of, expires_at: max(0, minutes(as_of, expires_at)),
    "结合 duration_minutes 更新估算卡倒计时。",
)
m(
    "source_version",
    "核对地图样例版本",
    "检查客户端保存的路线数据版本与当前演示夹具版本。",
    "上次缓存的路线版本还能继续用吗？",
    "version matches",
    lambda saved_version: (FIXTURE_VERSION, saved_version == FIXTURE_VERSION),
    "matches 为假时丢弃旧接驳估价并重查。",
)
m(
    "snapshot_binding",
    "核对估算是否对应本次输入",
    "重算快照指纹，检查路线、到站时间、估价时刻或有效时长是否被替换。",
    "这个报价引用真对应当前班次到站时间吗？",
    "matches",
    lambda quote_ref, route_ref, arrive_at, issued_at, ttl_minutes: quote_ref
    == fingerprint(route_ref, arrive_at, issued_at, ttl_minutes),
    "matches 为假时重新调用 map.estimate_snapshot。",
)
m(
    "route_source",
    "解释标准与补充路线来源",
    "识别该路线是否采用 A14 标准分钟及费用，说明补充夹具的数据口径。",
    "你这个路线估价是验收样例还是额外演示的？",
    "basis version",
    lambda route_ref: (
        "A14 标准分钟及费率；细分路段为补充样例"
        if get(route_ref) and route_ref in (RAIL, AIR)
        else "地图目录补充的公开路线样例",
        FIXTURE_VERSION,
    ),
    "将 basis 和 version 附在估价卡。",
)
m(
    "connection_behavior",
    "判定地图断联时的展示范围",
    "已关联可比较门到门时间和估价；断联降级为只展示票面价和班次。",
    "我把地图关掉，会少看哪些东西？",
    "status note",
    lambda connected: ("可估算", "可展示接驳耗时、费用和到会场时刻")
    if connected
    else ("地图未关联", "只展示班次和票面价；接驳、到会场时刻和全程价未知"),
    "按 status 切换展示范围，缺地图时保留原出行候选。",
)
m(
    "point_coverage",
    "检查目的地覆盖",
    "判断用户提供的目的地是否属于本地样例会场，未知时说明手填路径。",
    "这个目的地支持自动估接驳吗？",
    "matches note",
    lambda destination: (
        city_name(destination) in CITIES,
        "可使用会场样例" if city_name(destination) in CITIES else "未收录目的地，可手填接驳或仅比较票价",
    ),
    "matches 为真才调用 map.venue_estimate。",
)
m(
    "hub_match",
    "核对票务枢纽与路线",
    "将所选铁航到站公开名称与接驳路线起点相对照，阻止跨站误用。",
    "我的航班抵达机场，这条接驳是不是从那里走？",
    "matches from_place",
    lambda route_ref, from_place: (resolve(from_place) == points(route_ref)[0], points(route_ref)[0]),
    "matches 为假时重新用正确到站点检索路线。",
)
m(
    "destination_match",
    "核对日历会场与末段终点",
    "检查当前日历目的地是否与所选路线实际终点一致。",
    "会议换地方了，原接驳路线还到正确会场吗？",
    "matches destination_ref",
    lambda route_ref, destination: (points(route_ref)[-1] == destination, points(route_ref)[-1]),
    "matches 为假时不能沿用原 door_arrival，请重查目的地。",
)
m(
    "estimate_refresh_reason",
    "诊断缓存需要刷新的原因",
    "同时核对估算窗口、样例版本与地图关联情况，返回全部适用原因。",
    "为什么页面建议我重新查接驳？",
    "reasons",
    lambda connected, saved_version, as_of, issued_at, expires_at: [
        why
        for problem, why in (
            (not connected, "地图未关联"),
            (saved_version != FIXTURE_VERSION, "样例版本变化"),
            (freshness(as_of, issued_at, expires_at) != "有效", "超出估算有效区间"),
        )
        if problem
    ],
    "先恢复关联，再修正时间或重新生成估算。",
)
m(
    "manual_transfer",
    "接受手填接驳试算",
    "地图未覆盖时，按用户填写的接驳时间和费用推算到会时刻并标注来源。",
    "我知道接驳四十分钟二十元，按我的数算。",
    "door_arrival transfer_fen basis",
    lambda arrive_at, transfer_minutes, transfer_fen: (
        shift(arrive_at, transfer_minutes),
        transfer_fen,
        "用户手填的地面接驳估算",
    ),
    "将 door_arrival 与会议截止比较，basis 必须随结果展示。",
)


# 铁航交接、公开会合与路段执行指引（15）。
def standard_compare(rail_at, air_at, rail_base, air_base, deadline):
    return [
        {
            "mode": mode,
            "route_ref": k,
            "arrive_at": at,
            "door_arrival": tide(k, at),
            "estimated_total_fen": base + total(k, "fare_fen"),
            "on_time": instant(tide(k, at)) <= instant(deadline),
        }
        for mode, k, at, base in (("rail", RAIL, rail_at, rail_base), ("air", AIR, air_at, air_base))
    ]


for key, desc, sample in [
    ("rail_arrival", "铁路抵达枢纽时刻", DAY + "13:00:00+08:00"),
    ("air_arrival", "航空抵达枢纽时刻", DAY + "13:10:00+08:00"),
]:
    f(key, "string", desc + "，带时区 ISO 8601", sample, format="date-time")
f(
    "mode_options",
    "array",
    "铁航对比，含 mode、route_ref、arrive_at、door_arrival、estimated_total_fen、on_time",
    [],
    items=rows_schema(
        {
            k: F[k][0]
            for k in ("mode", "route_ref", "arrive_at", "door_arrival", "estimated_total_fen", "on_time")
        }
    ),
)
f("split_fen", "array", "按人员顺序给出应分摊的分数，合计严格等于团体估价", [], items={"type": "integer"})
f("first_fen", "integer", "铁路候选的单人票面价，单位分", 33800, minimum=0)
f("second_fen", "integer", "航空候选的单人票面价，单位分", 32000, minimum=0)


def current_leg(ref, arrive, now):
    stages = timetable(ref, arrive)
    tick = instant(now)
    for i, s in enumerate(stages, 1):
        if instant(s["start_at"]) <= tick < instant(s["end_at"]):
            return "途中", f"第 {i} 段：{s['from_place']} → {s['destination']}"
    return ("待抵达", "尚未到接驳起点") if tick < instant(arrive) else ("预计已到", "已过预计到会场时刻")


def same_meeting(a, b, arrive_a, arrive_b, point):
    def eta(ref, start):
        return instant(shift(start, sum(s["minutes"] for s in get(ref)["legs"][: via(ref, point)])))

    x, y = eta(a, arrive_a), eta(b, arrive_b)
    return max(x, y).isoformat(), int(abs((x - y).total_seconds()) // 60)


def split_exact(ref, n):
    per, remaining = divmod(group_cost(ref, n), n)
    return [per + int(i < remaining) for i in range(n)]


m(
    "rail_air_venue_compare",
    "并列铁路与航空到会方案",
    "对两类班次分别使用 A14 标准接驳，比较票加地面估价、门到会场与准点。",
    "同样去杭州会场，高铁和飞机哪个来得及？",
    "mode_options",
    lambda rail_arrival, air_arrival, first_fen, second_fen, arrive_by: standard_compare(
        rail_arrival, air_arrival, first_fen, second_fen, arrive_by
    ),
    "用 mode_options[].mode 匹配原班次，含接驳总价仅用于预算。",
)
m(
    "offer_annotation",
    "组装班次地图补充字段",
    "在给定班次引用上绑定标准接驳字段和预计全程价，以便回填出行比较卡。",
    "把地图算出来的到会场时间挂回这趟票上。",
    "offer_ref route_ref transfer_minutes transfer_fen door_arrival estimated_total_fen",
    lambda offer_ref, mode, destination, arrive_at, base_fen: annotation(
        offer_ref, mode, destination, arrive_at, base_fen
    ),
    "以 offer_ref 连接出行候选，其余字段用于展示或筛选。",
)
m(
    "transfer_brief",
    "生成接驳口述指引",
    "按路线标称分钟、费用和到场时刻生成会前可复述的一句话。",
    "把从车站怎么到会场简短说一下。",
    "note",
    lambda route_ref,
    arrive_at: f"从{points(route_ref)[0]}走{get(route_ref)['label']}，约 {total(route_ref, 'minutes')} 分钟，估价 {total(route_ref, 'fare_fen') / 100:.2f} 元，预计 {tide(route_ref, arrive_at)[11:16]} 到{points(route_ref)[-1]}。",
    "把 note 加入行程摘要，费用仍需显示为估价。",
)
m(
    "where_at_time",
    "预览某时刻所在路段",
    "结合估算时刻表，定位查询时刻对应的路段或前后阶段。",
    "按计划一点十分我应该在哪一段？",
    "status note",
    lambda route_ref, arrive_at, as_of: current_leg(route_ref, arrive_at, as_of),
    "将 status、note 作为模拟进度说明，不采集定位。",
    sample={"as_of": DAY + "13:10:00+08:00"},
)
m(
    "remaining_after_point",
    "计算经过点位后的剩余路程",
    "按所选路线从当前点位截取余段，合计剩余时间与步行米数。",
    "我到了会场西门，还要走多远多久？",
    "transfer_minutes walk_m",
    lambda route_ref, waypoint: tuple(
        sum(s[key] for s in get(route_ref)["legs"][via(route_ref, waypoint) :])
        for key in ("minutes", "walk_m")
    ),
    "将 transfer_minutes 加到用户手填的当前时刻。",
)
m(
    "boarding_point",
    "定位第一处乘车点",
    "从路段中找到首个有乘车方式的起点与方式；全步行时给出无需上车说明。",
    "下火车以后我具体在哪儿上接驳车？",
    "from_place method",
    lambda route_ref: next(
        ((s["from_place"], s["method"]) for s in get(route_ref)["legs"] if s["method"] != "步行"),
        (points(route_ref)[0], "全程步行"),
    ),
    "用 from_place 查 map.waypoint_eta，提示 method。",
)
m(
    "final_dropoff",
    "定位最后下车点",
    "逆序找到最后乘行路段的终点，纯步行路线返回起点并标明无需下车。",
    "最后一辆车要在哪个点下？",
    "destination_ref note",
    lambda route_ref: next(
        (
            (s["destination"], "最后乘行段的下车点")
            for s in reversed(get(route_ref)["legs"])
            if s["method"] != "步行"
        ),
        (points(route_ref)[0], "全程步行，无需下车"),
    ),
    "将 destination_ref 与后续步行指引关联。",
)
m(
    "meeting_sync",
    "同步两人的公开会合时间",
    "按各自抵达枢纽时刻和路线，计算两人都到指定共同点的最早时刻及先到者等待时间。",
    "同事搭车我走另一条路，几点能在会场会合？",
    "checkpoint_at duration_minutes",
    lambda route_ref, other_ref, rail_arrival, air_arrival, waypoint: same_meeting(
        route_ref, other_ref, rail_arrival, air_arrival, waypoint
    ),
    "将 checkpoint_at 发给本地会合计划预览。",
    sample={"route_ref": RAIL, "other_ref": AIR, "waypoint": VENUE},
)
m(
    "shared_fare_split",
    "按分精确分配团队估价",
    "按人数拆分整分费用，余数由前几位各多一分，各人合计严格等于团体估价。",
    "一车的接驳钱按人平摊到分怎么分？",
    "split_fen",
    lambda route_ref, passengers: split_exact(route_ref, passengers),
    "split_fen 用于用户核对，无收款或转账行为。",
    sample={"route_ref": "rail.taxi", "passengers": 3},
)
m(
    "station_buffer",
    "计算出站到首乘的走行时间",
    "只累计首次乘车前的步行分钟，用于到站后预留上车准备；纯步行时无乘车点。",
    "下火车后要多长时间能走到第一处上车点？",
    "duration_minutes matches",
    lambda route_ref: first_vehicle_access(route_ref),
    "matches 为真时 duration_minutes 可加到到站时刻估算抵达上车点。",
)
m(
    "service_at_boarding",
    "核对到上车点时能否运营",
    "将初段步行计入到上车点的时刻，再检查接驳服务营业区间；纯步行不受班次限制。",
    "下车走到接驳点时，这条线路还在运营吗？",
    "ready_at matches",
    lambda route_ref, arrive_at: boarding_open(route_ref, arrive_at),
    "matches 为假时改选可用路线或查次日首班。",
)
m(
    "wait_adjusted_arrival",
    "按等车时间修正抵达",
    "先算到上车点的时间，再按班距计等车并加入标称总耗时。",
    "如果我刚好错过一班接驳，还能几点到？",
    "door_arrival extra_minutes",
    lambda route_ref, arrive_at: wait_adjusted(route_ref, arrive_at),
    "door_arrival 用于加入班距的补充情景；A14 仍使用标准估算。",
)
m(
    "walk_only_difference",
    "衡量改为全步行的取舍",
    "在同一枢纽寻找全步行备选，返回相对原路线节省费用及增加或减少的分钟。",
    "我改为走路，能省多少钱、多用多久？",
    "route_ref delta_fen delta_minutes",
    lambda route_ref: walking_alternative(route_ref),
    "route_ref 可交给地图详情，delta_fen 为可节省金额。",
)
m(
    "fare_protection",
    "识别票款误含接驳",
    "以票方单人票面价、接驳估算和候选扣款额比较，提示是否把接驳误计入票款。",
    "这次票款确认里是不是把接驳费也算进去了？",
    "matches note",
    lambda route_ref, base_fen, other_fen: (
        other_fen == base_fen,
        "与票面价一致"
        if other_fen == base_fen
        else (
            "含地面估价，请回原出行报价核对"
            if other_fen == base_fen + total(route_ref, "fare_fen")
            else "金额与票面价不一致，请回原单核价"
        ),
    ),
    "matches 为假时返回票务场景；本工具不能创建或确认扣款。",
    sample={"other_fen": 35000},
)
m(
    "park_and_walk",
    "测算临近会场改步行的到达",
    "从选定的中途点起，按用户实测剩余步行米数与步速重新估计到会时刻。",
    "我在会场西门下车，剩下五百米自己走，几点到？",
    "door_arrival walking_minutes",
    lambda route_ref, waypoint, checkpoint_at, walk_m, speed_mpm: walk_from_point(
        route_ref, waypoint, checkpoint_at, walk_m, speed_mpm
    ),
    "用 door_arrival 重新比对会场截止，保留手填里程来源。",
)


def annotation(offer, mode, destination, at, base):
    ref = standard(mode, destination)
    duration, fee, door = estimate(mode, destination, at)
    return offer, ref, duration, fee, door, base + fee


def first_vehicle_access(ref):
    duration = 0
    for leg in get(ref)["legs"]:
        if leg["method"] != "步行":
            return duration, True
        duration += leg["minutes"]
    return 0, False


def boarding_open(ref, arrive):
    walk, has_vehicle = first_vehicle_access(ref)
    ready = shift(arrive, walk)
    clock = instant(ready).strftime("%H:%M")
    r = get(ref)
    return ready, not has_vehicle or r["opens"] <= clock < r["closes"]


def wait_adjusted(ref, arrive):
    walk, has_vehicle = first_vehicle_access(ref)
    ready = shift(arrive, walk)
    wait = minutes(ready, next_dispatch(ref, ready)) if has_vehicle else 0
    return shift(tide(ref, arrive), wait), wait


def walking_alternative(ref):
    k = next((k for k in refs(get(ref)["mode"]) if not ride_count(k)), None)
    if not k:
        raise ValueError("本枢纽没有全步行到会场的演示路线")
    return k, total(ref, "fare_fen") - total(k, "fare_fen"), total(k, "minutes") - total(ref, "minutes")


def walk_from_point(ref, point, at, metres, speed):
    via(ref, point)
    walk = (metres + speed - 1) // speed
    return shift(at, walk), walk
