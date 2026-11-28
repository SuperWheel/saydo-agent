"""Local transfer fixture. Canonical rail/air totals match travel._SERVICES.

The leg split, walking/accessibility data and alternative routes are additional
competition examples. They refer to public points, not coordinates or addresses.
"""

from itertools import pairwise

from ..travel_schedule import CITIES, MODES, city_name, hub

HUBS = {"rail": "杭州会场站", "air": "杭州会场机场"}
VENUE = "杭州会场"
RAIL = "rail.standard"
AIR = "air.standard"


def leg(start, end, method, minutes, fen, walk_m=0, stairs=0, exposed_m=0):
    return {
        "from_place": start,
        "destination": end,
        "method": method,
        "minutes": minutes,
        "fare_fen": fen,
        "walk_m": walk_m,
        "stairs": stairs,
        "exposed_m": exposed_m,
    }


def route(mode, title, opening, closing, headway, capacity, luggage, low, high, vehicle_fare, legs):
    return {
        "mode": mode,
        "label": title,
        "opens": opening,
        "closes": closing,
        "headway": headway,
        "capacity": capacity,
        "luggage": luggage,
        "min_delay": low,
        "max_delay": high,
        "vehicle_fare": vehicle_fare,
        "legs": legs,
    }


ROUTES = {
    RAIL: route(
        "rail",
        "铁路标准接驳",
        "06:00",
        "22:30",
        10,
        24,
        1,
        0,
        6,
        False,
        [
            leg(HUBS["rail"], "车站公交点", "步行", 4, 0, 220, 1, 50),
            leg("车站公交点", "会场西门", "接驳车", 16, 1200),
            leg("会场西门", VENUE, "步行", 5, 0, 300, 0, 110),
        ],
    ),
    AIR: route(
        "air",
        "航空标准接驳",
        "05:30",
        "23:00",
        15,
        36,
        2,
        0,
        12,
        False,
        [
            leg(HUBS["air"], "机场大巴点", "步行", 8, 0, 460, 0, 20),
            leg("机场大巴点", "会场东门", "机场大巴", 45, 4500),
            leg("会场东门", VENUE, "步行", 7, 0, 430, 0, 150),
        ],
    ),
    "rail.walk": route(
        "rail",
        "站后步行路线",
        "00:00",
        "24:00",
        0,
        99,
        1,
        0,
        8,
        False,
        [
            leg(HUBS["rail"], "河滨步道", "步行", 22, 0, 1400, 2, 1100),
            leg("河滨步道", VENUE, "步行", 16, 0, 950, 0, 800),
        ],
    ),
    "rail.taxi": route(
        "rail",
        "车站无障碍出租",
        "06:00",
        "23:59",
        0,
        3,
        2,
        0,
        10,
        True,
        [
            leg(HUBS["rail"], "车站上客点", "步行", 3, 0, 110, 0, 20),
            leg("车站上客点", "会场东门", "出租车", 12, 2600),
            leg("会场东门", VENUE, "步行", 3, 0, 130, 0, 40),
        ],
    ),
    "air.metro": route(
        "air",
        "机场轨道换乘",
        "06:00",
        "22:00",
        8,
        80,
        1,
        0,
        7,
        False,
        [
            leg(HUBS["air"], "机场轨道站", "步行", 8, 0, 400, 1, 0),
            leg("机场轨道站", "城东换乘站", "地铁", 36, 800),
            leg("城东换乘站", "会场地铁口", "市内公交", 19, 200),
            leg("会场地铁口", VENUE, "步行", 11, 0, 660, 1, 200),
        ],
    ),
    "air.taxi": route(
        "air",
        "机场无障碍出租",
        "00:00",
        "24:00",
        0,
        3,
        3,
        0,
        18,
        True,
        [
            leg(HUBS["air"], "机场上客点", "步行", 4, 0, 180, 0, 10),
            leg("机场上客点", "会场东门", "出租车", 38, 9800),
            leg("会场东门", VENUE, "步行", 3, 0, 130, 0, 40),
        ],
    ),
}


def _city_route(city, mode):
    station, minutes, fen = hub(mode, city)
    method = "市内接驳" if mode == "rail" else "机场大巴"
    return route(mode, city + method, "05:30", "24:00", 15, 30, 2, 0, 10, False,
                 [leg(station, city + "会场", method, minutes, fen)])


CITY_ROUTES = {f"{mode}.{city}": _city_route(city, mode) for city in CITIES for mode in MODES}


def get(ref):
    if ref in ROUTES:
        return ROUTES[ref]
    if ref in CITY_ROUTES:
        return CITY_ROUTES[ref]
    raise ValueError("本地路线不存在，请按 rail 或 air 列出可用路线")


def total(ref, key):
    return sum(s[key] for s in get(ref)["legs"])


def ride_count(ref):
    return sum(s["method"] != "步行" for s in get(ref)["legs"])


def refs(mode):
    return [k for k, r in ROUTES.items() if r["mode"] == mode]


def points(ref):
    stages = get(ref)["legs"]
    return [stages[0]["from_place"]] + [s["destination"] for s in stages]


def standard(mode, destination):
    city = city_name(destination)
    if city not in CITIES or mode not in MODES:
        raise ValueError("公开会场或抵达方式未收录，地图无法估计；可保留票价和班次")
    return mode + ".standard" if city == "杭州" else f"{mode}.{city}"


def via(ref, waypoint):
    p = points(ref)
    if waypoint not in p:
        raise ValueError("该点不在所选路线，请先查询沿途公开点位")
    return p.index(waypoint)


def section(ref, start, end):
    a, b = via(ref, start), via(ref, end)
    if a >= b:
        raise ValueError("请按路线顺序选择两个不同的沿途点")
    return get(ref)["legs"][a:b]


def summary(ref):
    return dict(
        route_ref=ref,
        label=get(ref)["label"],
        transfer_minutes=total(ref, "minutes"),
        transfer_fen=total(ref, "fare_fen"),
    )


def changes(ref):
    return [a["destination"] for a, b in pairwise(get(ref)["legs"]) if a["method"] != b["method"]]
