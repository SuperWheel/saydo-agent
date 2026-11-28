"""固定种子的七天铁航时刻模板。日期和库存状态在查询时填写。"""

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import permutations
from math import asin, cos, radians, sin, sqrt
from random import Random

SEED = 20261129
WEEK_DAYS = 7
# 以本次演示的首日为模板 1。重启及演示时钟快进都不会重新设定锚点。
ANCHOR_DATE = date.fromisoformat(os.getenv("DEMO_DATE", "").strip() or "2026-11-29")

# 城市中心坐标仅用于估计距离。接驳成本按到达城市和枢纽区位估算，单位为分钟、分。
CITY_HUBS = {
    "北京": ((39.90, 116.41), ("北京西站", 30, 1500), ("北京首都国际机场", 65, 4500)),
    "上海": ((31.23, 121.47), ("上海虹桥站", 35, 1800), ("上海虹桥国际机场", 50, 3500)),
    "广州": ((23.13, 113.26), ("广州南站", 40, 1800), ("广州白云国际机场", 70, 4800)),
    "深圳": ((22.54, 114.06), ("深圳北站", 30, 1200), ("深圳宝安国际机场", 55, 3500)),
    "杭州": ((30.27, 120.16), ("杭州东站", 25, 1200), ("杭州萧山国际机场", 60, 4500)),
    "南京": ((32.06, 118.80), ("南京南站", 30, 1200), ("南京禄口国际机场", 60, 3800)),
    "成都": ((30.57, 104.07), ("成都东站", 30, 1200), ("成都双流国际机场", 55, 3500)),
    "武汉": ((30.59, 114.31), ("武汉站", 35, 1500), ("武汉天河国际机场", 60, 4000)),
    "西安": ((34.34, 108.94), ("西安北站", 35, 1400), ("西安咸阳国际机场", 65, 4200)),
    "重庆": ((29.56, 106.55), ("重庆西站", 40, 1800), ("重庆江北国际机场", 60, 3800)),
}
CITIES = tuple(CITY_HUBS)
MODES = ("rail", "air")
AIRLINES = ("CA", "MU", "CZ", "ZH", "HU", "3U", "MF", "FM")
LEGACY_SERVICES = {
    "rail": ("G7301", "二等座", 33800, time(10, 0), time(13, 0), 25, 1200),
    "air": ("MU5101", "经济舱", 32000, time(11, 0), time(13, 10), 60, 4500),
}
LEGACY_VARIANTS = (
    "standard", "later", "unreleased", "standby", "no_waitlist", "presale", "paid_standby",
    "standby_timeout", "pending_issue",
)


@dataclass(frozen=True, slots=True)
class Service:
    mode: str
    service_no: str
    variant: str
    class_label: str
    base_fen: int
    depart_minute: int
    duration_minutes: int
    departure_station: str
    arrival_station: str

    def times(self, day: date) -> tuple[datetime, datetime]:
        departure = datetime.combine(day, time.min) + timedelta(minutes=self.depart_minute)
        return departure, departure + timedelta(minutes=self.duration_minutes)


def city_name(place: str) -> str:
    return place.strip().removesuffix("会场").removesuffix("市")


def legacy_route(from_place: str, destination: str) -> bool:
    return city_name(from_place) == "上海" and city_name(destination) == "杭州"


def hub(mode: str, city: str) -> tuple[str, int, int]:
    return CITY_HUBS[city][1 + MODES.index(mode)]


def _distance_km(origin: str, destination: str) -> int:
    lat1, lon1 = map(radians, CITY_HUBS[origin][0])
    lat2, lon2 = map(radians, CITY_HUBS[destination][0])
    half_chord = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(12742 * asin(sqrt(half_chord)))


def _generate_templates() -> tuple[dict[tuple[str, str], tuple[Service, ...]], ...]:
    rng = Random(SEED)
    pairs = tuple(permutations(CITIES, 2))
    days = []
    for index in range(WEEK_DAYS):
        day = {}
        for route_index, (origin, destination) in enumerate(pairs):
            km = _distance_km(origin, destination)
            original_route = legacy_route(origin, destination)
            services = []
            for mode in MODES:
                rail = mode == "rail"
                station = hub(mode, origin)[0]
                arrival_station, transfer_minutes, _ = hub(mode, destination)
                for slot in range(rng.randint(2, 4)):
                    number = 1000 + (index * len(pairs) + route_index) * 4 + slot
                    prefix = "G" if rail else rng.choice(AIRLINES)
                    service_no = f"{prefix}{number}"
                    variant = f"scheduled.{service_no}" if slot or original_route else "standard"
                    cabin = "二等座" if rail else "经济舱"
                    # 高铁计入绕行和沿途停站；航班时长计入机场滑行与起降。
                    duration = (max(25, 12 + round(km * 0.28)) if rail else 55 + round(km / 13))
                    duration += rng.randint(0, 9)
                    fare_yuan = (max(39, 18 + round(km * 0.42)) if rail else 240 + round(km * 0.40))
                    fare_yuan += rng.randint(0, 20 if rail else 100)
                    # 将班次分散到四个时段，最长线路也留出当日到会场的接驳时间。
                    last_departure = min(19 * 60, 23 * 60 - duration - transfer_minutes)
                    step = (last_departure - 6 * 60) // 4
                    departure = 6 * 60 + slot * step + rng.randrange(step)
                    services.append(Service(mode, service_no, variant, cabin, fare_yuan * 100,
                                            departure, duration, station, arrival_station))
            day[origin, destination] = tuple(services)
        days.append(day)
    return tuple(days)


TEMPLATES = _generate_templates()


def scheduled_services(day: date, from_place: str, destination: str) -> tuple[Service, ...]:
    index = (day - ANCHOR_DATE).days % WEEK_DAYS
    return TEMPLATES[index].get((city_name(from_place), city_name(destination)), ())


def legacy_service(mode: str, variant: str, from_place: str, destination: str) -> Service:
    number, cabin, fare, depart, arrive, _, _ = LEGACY_SERVICES[mode]
    index = LEGACY_VARIANTS.index(variant)
    offset = 20 if variant == "later" else index
    suffix = "站" if mode == "rail" else "机场"
    depart_minute = depart.hour * 60 + depart.minute
    duration = arrive.hour * 60 + arrive.minute - depart_minute
    return Service(mode, number[:-2] + f"{index + 1:02d}", variant, cabin, fare + (2000 if variant == "later" else 0),
                   depart_minute + offset, duration, from_place + suffix, destination + suffix)
