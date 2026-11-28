"""赛历固定开户日 2026-11-28。事件规则与本人样例来自 scenes/calendar.py。"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta

from .cal_catalog import TZ, data_field, day, instant, minutes, register, shift

TOOLS = []
SEED_DAY = date(2026, 11, 28)
TRIP_DAY = SEED_DAY + timedelta(days=3)
BIRTHDAY = SEED_DAY + timedelta(days=14)
DEMO_DAY = TRIP_DAY.isoformat()
MEAL = "event-demo-meal-" + DEMO_DAY
TRIP = "event-demo-trip-" + DEMO_DAY
BIRTH = "event-demo-occasion-" + BIRTHDAY.isoformat()
NOON = DEMO_DAY + "T12:00:00+08:00"
MEETING = DEMO_DAY + "T14:00:00+08:00"
F = {}


def f(key, typ, desc, sample, **kw):
    F[key] = data_field(typ, desc, sample, **kw)


def strings(**fields):
    for key, (desc, sample) in fields.items():
        f(key, "string", desc, sample, minLength=1)


strings(
    event_ref=("本人样例日历事件号，event-demo-用途-YYYY-MM-DD", TRIP),
    date=("场景所在本地日期，YYYY-MM-DD", DEMO_DAY),
    end_date=("查询末日，包含当天", "2026-12-15"),
    keyword=("事件名称的非空检索片段", "会议"),
    label=("日历事件名称", "杭州出差会议"),
    destination=("公开的会场引用，可传给地图", "杭州会场"),
    from_place=("出行起点的公开地区名", "上海"),
    event_key=("提醒去重用原事件号或银行流水号", BIRTH),
    txn_no=("仅限演示的已入账工资流水引用", "demo-salary-nov"),
    category=("银行回执的分类名称", "工资"),
    direction=("银行流水方向，in 或 out", "in"),
    status=("银行流水结果状态", "succeeded"),
    period=("待处理账期，YYYY-MM", "2026-12"),
    household_ref=("演示已绑定机构户号引用（例如 HH-E），与账单号分开", "HH-E"),
    rule_ref=("本地规则引用", "routine-home"),
    request_key=("按原事件和用途计算的本地幂等键", "demo"),
    currency_month=("归属月份，YYYY-MM", "2026-12"),
    decision=("用户明确选择的提醒意图", "prepare"),
    state=("计算得到的时间或业务阶段，中文", "进行中"),
    next_date=("下一触发本地日期", DEMO_DAY),
    previous_date=("上一次触发日期", DEMO_DAY),
    start_date=("周期起始日期", DEMO_DAY),
    weekday=("本地日期对应星期", "星期二"),
    local_date=("转换到东八区后的日期", DEMO_DAY),
    message=("可展示的提示文本", "请补充预算"),
    target_ref=("可交接的公开原引用", TRIP),
    plan_kind=("建议的下一步业务类型", "trip"),
    digest=("交给演示界面的简短摘要", "日程"),
    gift_date=("已知的家庭生日日期；未知填空字符串", "2026-12-12"),
)
f("gift_date", "string", "已知的生日日期 YYYY-MM-DD；未知时传空字符串", "2026-12-12")
f(
    "purpose",
    "string",
    "日历业务过滤：meal 午餐、trip 出差、occasion 生日",
    "trip",
    enum=["meal", "trip", "occasion"],
)
for key, (desc, sample) in {
    "start_at": ("计算窗口开始时刻", NOON),
    "end_at": ("计算窗口截止时刻", MEETING),
    "as_of": ("演示时钟的查询时刻", NOON),
    "arrive_by": ("到会场截止", MEETING),
    "deliver_before": ("外卖送达截止", DEMO_DAY + "T12:30:00+08:00"),
    "eta_at": ("服务方给出的预计送达或完工时刻", DEMO_DAY + "T12:26:00+08:00"),
    "depart_at": ("交通服务预计出发时刻", DEMO_DAY + "T10:00:00+08:00"),
    "remind_at": ("推算出的提醒时刻", NOON),
    "ready_at": ("完成准备或最早可开始时刻", NOON),
    "cutoff_at": ("倒排最晚办理时刻", NOON),
    "door_arrival": ("地图估算到会场时刻", MEETING),
    "expires_at": ("机构报价、提醒或意向失效时刻", MEETING),
    "sale_at": ("票方发布的开售时刻", MEETING),
    "old_start": ("变更前事件开始时刻", NOON),
}.items():
    f(key, "string", desc + "，带时区 ISO 8601", sample, format="date-time")
for key, desc, sample, low, high in [
    ("buffer_minutes", "预留缓冲分钟", 10, 0, 1440),
    ("duration_minutes", "办理或活动持续分钟", 30, 1, 1440),
    ("lead_days", "提前准备的天数", 3, 0, 365),
    ("horizon_days", "向前查询自然日数", 30, 0, 93),
    ("version", "事件当前版本", 1, 1, 999999),
    ("known_version", "客户端保存的事件版本", 1, 1, 999999),
    ("budget_fen", "本人本次预算（分），0 表示未指定", 38000, 0, 100000000),
    ("amount_fen", "工资净入账额（分）", 800000, 0, 100000000),
    ("reserve_fen", "需保留的生活费（分）", 200000, 0, 100000000),
    ("percent", "提议存入的工资百分比", 10, 0, 100),
    ("month_day", "每月触发日，短月取月底", 5, 1, 31),
    ("interval_days", "规则重复间隔天数", 7, 1, 366),
    ("workday_index", "工作日次序（周一至五）", 3, 1, 23),
    ("count", "匹配记录数", 1, 0, 10000),
    ("total_minutes", "持续或合计分钟数", 60, 0, 999999),
    ("delta_minutes", "有符号分钟差，负数表示不足或提前", 5, -999999, 999999),
    ("days_left", "有符号自然日差", 3, -999999, 999999),
    ("estimate_fen", "估算金额，分", 100, 0, 100000000),
    ("travel_minutes", "地图返回的接驳时间，分钟", 25, 0, 1440),
    ("servings", "共同用餐人数", 2, 1, 99),
]:
    f(key, "integer", desc, sample, minimum=low, maximum=high)
for key, desc in {
    "matches": "本次判断是否满足条件",
    "connected": "本人在比赛场景已关联此服务",
    "paused": "用户是否已暂停规则",
    "accepted": "用户是否明确同意下一步",
    "acknowledged": "提醒是否已被用户处理",
}.items():
    f(key, "boolean", desc, key == "connected")
for key, desc, sample in [
    ("items", "匹配事件快照，含 event_ref、start_at、end_at、label、version；出差另含 destination_ref", []),
    ("refs", "按序引用列表；日程工具用本人事件号，提醒队列也可含工资流水号", [TRIP, MEAL]),
    ("seen", "本次扫描前已处理的原始业务键", [BIRTH]),
    ("slots", "可用区间，成员含 start_at 和 end_at", []),
    ("dates", "自然日期列表（YYYY-MM-DD）", []),
    ("missing", "进入下一步尚缺的参数名", []),
]:
    f(key, "array", desc, sample, items={"type": "object" if key in ("items", "slots") else "string"})

# Expose the fixture payload inside every result array to plain schema clients.
event_fields = {name: F[name][0] for name in ("event_ref", "label", "start_at", "end_at", "version")}
event_fields["destination_ref"] = {"type": "string", "description": "出差会议的公开地点引用"}
F["items"][0]["items"] = {
    "type": "object",
    "properties": event_fields,
    "required": ["event_ref", "label", "start_at", "end_at", "version"],
    "additionalProperties": False,
}
F["slots"][0]["items"] = {
    "type": "object",
    "properties": {k: F[k][0] for k in ("start_at", "end_at")},
    "required": ["start_at", "end_at"],
    "additionalProperties": False,
}


def at(d, h, m=0):
    return datetime.combine(d, time(h, m), TZ).isoformat(timespec="seconds")


def records(d):
    specs = [("meal", "午间会议", 12, 40)]
    if d == TRIP_DAY:
        specs.append(("trip", "杭州出差会议", 14, 0))
    if (d.month, d.day) == (BIRTHDAY.month, BIRTHDAY.day):
        specs.append(("occasion", "家人生日", 9, 0))
    rows = []
    for purpose, label, h, m in specs:
        start = at(d, h, m)
        row = dict(
            event_ref=f"event-demo-{purpose}-{d}",
            label=label,
            start_at=start,
            end_at=shift(start, 60),
            version=1,
        )
        if purpose == "trip":
            row["destination_ref"] = "杭州会场"
        rows.append(row)
    return sorted(rows, key=lambda r: r["start_at"])


def event(ref, kind=None):
    for row in records(day(ref[-10:])):
        if row["event_ref"] == ref and (not kind or ref.startswith(f"event-demo-{kind}-")):
            return row
    raise ValueError("本人样例中没有该用途的日历事件，请按日期重新查询或手填")


def window(start, end):
    if not 0 <= minutes(start, end) <= 93 * 1440:
        raise ValueError("时间窗须按先后顺序，且跨度不得超过 93 天")
    return instant(start), instant(end)


def dates(start, end):
    a, b = day(start), day(end)
    if not 0 <= (b - a).days <= 93:
        raise ValueError("起止日无效，请分段查询 93 天以内的日期")
    return [a + timedelta(days=n) for n in range((b - a).days + 1)]


def scoped(dateset):
    return [row for d in dateset for row in records(d)]


def bounds(start, end):
    a, b = window(start, end)
    return a, b, scoped(dates(a.date().isoformat(), b.date().isoformat()))


def free(start, end):
    a, b, rows = bounds(start, end)
    result = []
    for row in rows:
        s, t = instant(row["start_at"]), instant(row["end_at"])
        if t <= a or s >= b:
            continue
        if a < s:
            result.append(dict(start_at=a.isoformat(), end_at=s.isoformat()))
        a = max(a, t)
    if a < b:
        result.append(dict(start_at=a.isoformat(), end_at=b.isoformat()))
    return result


def add_days(value, n):
    return (day(value) + timedelta(days=n)).isoformat()


def nth(d, month_day, offset=0):
    zero = d.year * 12 + d.month - 1 + offset
    y, m = divmod(zero, 12)
    return date(y, m + 1, min(month_day, monthrange(y, m + 1)[1]))


def occurrence(d):
    value = date(d.year, BIRTHDAY.month, BIRTHDAY.day)
    return value if value >= d else value.replace(year=d.year + 1)


def workday(d, step):
    while d.weekday() >= 5:
        d += timedelta(days=step)
    return d.isoformat()


SOURCES = [
    "app/scenes/calendar.py:_events",
    "app/scenes/calendar.py:events",
    "app/scenes/api.py:calendar_events",
    "app/mcp_catalog/calendar_tools.py",
]
READ = "仅使用已关联的本人演示日历；只读样例并在内存中计算，无资金动作。"
FALLBACK = "日期或本人引用不符时重新查日历；断联可由用户手填日期、地点和截止时刻。"


def section(extra=(), fallback=FALLBACK, permission=READ):
    return register(TOOLS, "calendar", F, SOURCES + list(extra), permission, fallback)


c = section()
# 事件查找和版本核验（16）。
c(
    "day_agenda",
    "查看当日议程",
    "按东八区的一个自然日列出所有样例事件，依开始时间排序。",
    "我周二有哪些安排？",
    "items",
    lambda date: records(day(date)),
    "将 items[].event_ref 交给 calendar.event_summary。",
)
c(
    "purpose_search",
    "按用途找日程",
    "在指定起止日内检索某一用途的日程。",
    "这两周有什么生日？",
    "items",
    lambda date, end_date, purpose: [
        r for r in scoped(dates(date, end_date)) if f"-{purpose}-" in r["event_ref"]
    ],
    "把 items[].event_ref 交到对应午餐、生日或出差场景。",
)
c(
    "title_search",
    "按名称搜事件",
    "在日期范围内对事件名称做片段匹配。",
    "下半月有没有名字里带会议的？",
    "items",
    lambda date, end_date, keyword: [r for r in scoped(dates(date, end_date)) if keyword in r["label"]],
    "以 items[].event_ref 读取日程详情。",
)
c(
    "event_summary",
    "查看事件摘要",
    "以本人事件号返回标题、起止时间和当前版本。",
    "点开这条出差会议看看。",
    "label start_at end_at version",
    lambda event_ref: tuple(event(event_ref)[k] for k in ("label", "start_at", "end_at", "version")),
    "把 start_at、end_at 用于冲突检查，保留 version 供刷新。",
)
c(
    "version_check",
    "核对日历版本",
    "用已保存版本核对当前事件，判断计划是否需要重算。",
    "我的会议引用还是最新的吗？",
    "matches version",
    lambda event_ref, known_version: (
        event(event_ref)["version"] == known_version,
        event(event_ref)["version"],
    ),
    "matches 为假时重新读取日程并重算关联的截止。",
)
c(
    "starts_in_window",
    "按开始时刻筛选",
    "仅保留开始时刻位于查询闭区间内的日程。",
    "午饭前开始的会有哪些？",
    "items",
    lambda start_at, end_at: [
        r for a, b, rows in [bounds(start_at, end_at)] for r in rows if a <= instant(r["start_at"]) <= b
    ],
    "把 items[].start_at 作为下一步排序依据。",
)
c(
    "active_now",
    "定位正在进行的事件",
    "开始时刻包含、结束时刻排除，定位当前占用。",
    "我现在在开哪个会？",
    "items",
    lambda as_of: [
        r
        for r in records(instant(as_of).date())
        if instant(r["start_at"]) <= instant(as_of) < instant(r["end_at"])
    ],
    "用 items[].end_at 回复何时恢复空闲。",
)
c(
    "next_event",
    "寻找下一项安排",
    "从查询时刻起向前三天找首个尚未开始的事件。",
    "接下来最早的日程是什么？",
    "items",
    lambda as_of: [
        r
        for r in scoped([instant(as_of).date() + timedelta(days=n) for n in range(4)])
        if instant(r["start_at"]) >= instant(as_of)
    ][:1],
    "拿首项的 start_at 计算剩余准备时间。",
)
c(
    "last_ended",
    "回看最近结束的安排",
    "在当前及前一天的日程中查找最近已结束的安排。",
    "刚结束的会是哪场？",
    "items",
    lambda as_of: [
        r
        for r in scoped([instant(as_of).date() - timedelta(days=1), instant(as_of).date()])
        if instant(r["end_at"]) <= instant(as_of)
    ][-1:],
    "将 end_at 用作活动复盘起点。",
)
c(
    "days_with_events",
    "列出有目标安排的日期",
    "按用途投影出有效日期，用于日历打点。",
    "哪些天需要准备出差？",
    "dates",
    lambda date, end_date, purpose: [
        str(d) for d in dates(date, end_date) if any(f"-{purpose}-" in r["event_ref"] for r in records(d))
    ],
    "将 dates 作为日历高亮日期。",
)
c(
    "count_occurrences",
    "统计用途出现次数",
    "统计给定周期内指定用途在本人样例中的事件总数。",
    "这个周期有多少次午间会议？",
    "count",
    lambda date, end_date, purpose: sum(
        f"-{purpose}-" in r["event_ref"] for r in scoped(dates(date, end_date))
    ),
    "将 count 填到周期摘要。",
)
c(
    "next_destination",
    "找有目的地的安排",
    "查找给定日期以后有公开目的地引用的最早一项。",
    "下一场要去外地的会在哪儿？",
    "items",
    lambda date, horizon_days: [
        r for r in scoped(dates(date, add_days(date, horizon_days))) if r.get("destination_ref")
    ][:1],
    "items[0].destination_ref 可作 map.venue_estimate.destination。",
)
c(
    "dedupe_events",
    "按原引用合并事件",
    "去除重复的本人事件号，保留首次出现顺序并校验归属。",
    "这两次扫描的日程帮我合并一下。",
    "refs",
    lambda refs: list(dict.fromkeys(event(k)["event_ref"] for k in refs)),
    "把唯一 refs 交给提醒队列预览。",
)
c(
    "order_by_time",
    "按发生时间排计划",
    "校验给定的本人事件列表，按开始时间排列。",
    "几件事按先后给我排一下。",
    "refs",
    lambda refs: sorted(refs, key=lambda k: event(k)["start_at"]),
    "按 refs 顺序展示办理卡。",
)
c(
    "weekday_label",
    "换算日历星期",
    "将 ISO 本地日期换算成中文星期，便于口头核对。",
    "那天是周几？",
    "weekday",
    lambda date: "星期" + "一二三四五六日"[day(date).weekday()],
    "把 weekday 与 date 一并读给用户。",
)
c(
    "local_day",
    "对齐演示时区",
    "把带任意时区的事件时刻折算为上海时区自然日。",
    "这个 UTC 时间在我的日历算哪天？",
    "local_date",
    lambda start_at: instant(start_at).date().isoformat(),
    "local_date 可直接传 calendar.day_agenda.date。",
)

# 空闲、占用及重排（18）。
c(
    "free_windows",
    "求空闲区间",
    "从查询窗中扣除所有重叠日程，返回剩余区间。",
    "午饭到下午之间什么时候有空？",
    "slots",
    lambda start_at, end_at: free(start_at, end_at),
    "slots[].start_at/end_at 可用于安排取货或出发。",
)
c(
    "overlap_events",
    "找出时间冲突",
    "按半开区间求交，同时捕获在查询开始前已经开始的日程。",
    "这个时间段会撞到哪些安排？",
    "items",
    lambda start_at, end_at: [
        r
        for a, b, rows in [bounds(start_at, end_at)]
        for r in rows
        if a < b and instant(r["start_at"]) < b and instant(r["end_at"]) > a
    ],
    "用冲突 items[].event_ref 让用户选其他时段。",
)
c(
    "free_minutes",
    "统计可支配时间",
    "合计所有空闲区间的整分钟数。",
    "我下午一共还能腾多少分钟？",
    "total_minutes",
    lambda start_at, end_at: sum(minutes(s["start_at"], s["end_at"]) for s in free(start_at, end_at)),
    "用 total_minutes 核对待办工作量。",
)
c(
    "longest_gap",
    "挑选最长连续空档",
    "从可用区间里返回最长的一段，同长取最早。",
    "哪一段最适合处理耗时的事？",
    "slots",
    lambda start_at, end_at: sorted(
        free(start_at, end_at), key=lambda s: -minutes(s["start_at"], s["end_at"])
    )[:1],
    "把选中的起止时刻带入预约草稿。",
)
c(
    "first_fit",
    "寻找首个足长时段",
    "按任务所需分钟选择第一个足长空档，截取刚好足够的时段。",
    "我想找半小时连续办事，最早何时？",
    "slots",
    lambda start_at, end_at, duration_minutes: [
        dict(start_at=s["start_at"], end_at=shift(s["start_at"], duration_minutes))
        for s in free(start_at, end_at)
        if minutes(s["start_at"], s["end_at"]) >= duration_minutes
    ][:1],
    "slots 为空则调整时长或结束时刻。",
)
c(
    "busy_share",
    "测算日程占用比例",
    "求指定窗口内会议占用分钟占总分钟的百分比。",
    "午后有多少比例时间已被占？",
    "percent",
    lambda start_at, end_at: busy_share(start_at, end_at),
    "用 percent 判断是否推迟非紧急事项。",
)
c(
    "event_phase",
    "判读事件阶段",
    "按演示时钟判断事件未开始、进行中或已结束。",
    "这场会已经开完了吗？",
    "state",
    lambda event_ref, as_of: "未开始"
    if instant(as_of) < instant(event(event_ref)["start_at"])
    else ("已结束" if instant(as_of) >= instant(event(event_ref)["end_at"]) else "进行中"),
    "按 state 展示会前、会中或会后提醒。",
)
c(
    "meeting_length",
    "计算会议时长",
    "从原事件起止时刻计算实际占用分钟。",
    "安排给这场会多长时间？",
    "total_minutes",
    lambda event_ref: minutes(event(event_ref)["start_at"], event(event_ref)["end_at"]),
    "把 total_minutes 用于行程占用说明。",
)
c(
    "countdown",
    "计算开始倒计时",
    "给出相对原事件开始的有符号分钟差。",
    "距离会议开始还剩多久？",
    "delta_minutes",
    lambda event_ref, as_of: minutes(as_of, event(event_ref)["start_at"]),
    "delta_minutes 为负说明已过开始时间。",
)
c(
    "change_impact",
    "计算会议改期偏移",
    "对比客户端保留的旧开始时刻与当前日历，报告变化方向与分钟。",
    "会议和原来相比推迟了多久？",
    "delta_minutes",
    lambda event_ref, old_start: minutes(old_start, event(event_ref)["start_at"]),
    "delta_minutes 变化时重新比对票务到会场时间。",
)
c(
    "preparation_start",
    "倒排准备时间",
    "从开始时刻扣除准备工作时长，再预留缓冲。",
    "什么时候开始准备材料来得及？",
    "ready_at",
    lambda event_ref, duration_minutes, buffer_minutes: shift(
        event(event_ref)["start_at"], -duration_minutes - buffer_minutes
    ),
    "ready_at 可交给提醒预览。",
)
c(
    "post_event_ready",
    "计算会后可用时刻",
    "在会议结束后追加收尾时间作为下一项任务的开始。",
    "会后给我留十分钟整理，几点能出发？",
    "ready_at",
    lambda event_ref, buffer_minutes: shift(event(event_ref)["end_at"], buffer_minutes),
    "将 ready_at 用作后续活动的开始边界。",
)
c(
    "between_events",
    "计算相邻活动衔接",
    "用第一个事件的结束与第二个事件的开始计算空档。",
    "午间会结束到出差会开始相隔多久？",
    "delta_minutes",
    lambda refs: between(refs),
    "delta_minutes < 0 时提示安排重叠。",
    sample={"refs": [MEAL, TRIP]},
)
c(
    "date_distance",
    "计算跨日提前量",
    "按本地自然日计算今天与事件日期的差值。",
    "还有几天到出差那天？",
    "days_left",
    lambda date, event_ref: (instant(event(event_ref)["start_at"]).date() - day(date)).days,
    "以 days_left 设置按天倒计时。",
)
c(
    "available_dates",
    "找有整段空闲的日子",
    "逐日扫描 09:00 至 17:00，只保留有一段满足任务时长的日期。",
    "这几天哪些日子能抽出两小时？",
    "dates",
    lambda date, end_date, duration_minutes: [
        str(d)
        for d in dates(date, end_date)
        if any(minutes(s["start_at"], s["end_at"]) >= duration_minutes for s in free(at(d, 9), at(d, 17)))
    ],
    "把可选 dates 交给用户，再按日查详细空档。",
)
c(
    "quiet_until",
    "求会议期间的延后提醒时刻",
    "提醒落在会议中则延至会议结束，否则保留原时刻。",
    "提醒碰上开会就延到会后。",
    "remind_at",
    lambda as_of: next(
        (
            r["end_at"]
            for r in records(instant(as_of).date())
            if instant(r["start_at"]) <= instant(as_of) < instant(r["end_at"])
        ),
        instant(as_of).isoformat(),
    ),
    "把 remind_at 作为消息展示计划。",
)
c(
    "remaining_workday",
    "计算当天剩余办公空档",
    "按 17:00 下班计算当天此刻以后的未占用分钟。",
    "下班前我还有多少空闲时间？",
    "total_minutes",
    lambda as_of: sum(minutes(s["start_at"], s["end_at"]) for s in free(as_of, at(instant(as_of).date(), 17)))
    if instant(as_of).hour < 17
    else 0,
    "用 total_minutes 判断今天能否新增待办。",
)
c(
    "latest_fit",
    "从截止倒排连续空档",
    "反向查找截止前最后一段足够长的空档，靠末端安排。",
    "这个任务最晚能安排到几点？",
    "slots",
    lambda start_at, end_at, duration_minutes: [
        dict(start_at=shift(s["end_at"], -duration_minutes), end_at=s["end_at"])
        for s in reversed(free(start_at, end_at))
        if minutes(s["start_at"], s["end_at"]) >= duration_minutes
    ][:1],
    "将选中 slots[0] 作为倒排计划。",
)


def busy_share(start, end):
    slots = free(start, end)
    total = minutes(start, end)
    if total <= 0:
        raise ValueError("占用比例需要至少一分钟的有效时间窗")
    return round(100 * (total - sum(minutes(s["start_at"], s["end_at"]) for s in slots)) / total)


def between(refs):
    if len(refs) != 2:
        raise ValueError("请按前后顺序给两个本人事件号")
    return minutes(event(refs[0])["end_at"], event(refs[1])["start_at"])


# 午餐计划（12）。午间会议从 12:40 开始，扣 10 分钟得到 A06 的 12:30。
c = section(["app/scenes/commerce.py:food_menu", "app/scenes/commerce.py:FoodOptionsIn"])


def lunch(ref):
    return event(ref, "meal")["start_at"]


c(
    "lunch_deadline",
    "推导午餐送达截止",
    "从当日午间会议开始时刻扣除用户要求的用餐缓冲。",
    "我十二点四十开会，餐提前十分钟送到。",
    "deliver_before",
    lambda event_ref, buffer_minutes: shift(lunch(event_ref), -buffer_minutes),
    "deliver_before 直接填外卖 FoodOptionsIn.deliver_before。",
    sample={"event_ref": MEAL},
)
c(
    "meal_margin",
    "核对送达余量",
    "计算候选餐品送达相对截止的有符号余量。",
    "这份饭还能早到几分钟？",
    "delta_minutes",
    lambda deliver_before, eta_at: minutes(eta_at, deliver_before),
    "delta_minutes 为负时展示预计超时。",
)
c(
    "eat_before_meeting",
    "核对剩余用餐时长",
    "判断送达以后是否还剩指定分钟用于用餐。",
    "十二点二十六到，能留十五分钟吃饭吗？",
    "matches",
    lambda event_ref, eta_at, duration_minutes: minutes(eta_at, lunch(event_ref)) >= duration_minutes,
    "matches 为假时让用户选择更早送达的候选。",
    sample={"event_ref": MEAL, "duration_minutes": 15},
)
c(
    "meal_order_cutoff",
    "倒排午餐下单截止",
    "从送达截止扣除商家履约时间，得到最晚发单时刻。",
    "配送要二十六分钟，我最晚几点提交？",
    "cutoff_at",
    lambda deliver_before, duration_minutes: shift(deliver_before, -duration_minutes),
    "cutoff_at 用于候选卡截止提示。",
    sample={"duration_minutes": 26},
)
c(
    "lunch_after_meeting",
    "寻找会后备选午餐时段",
    "会前送达不合适时，选择会后的一个连续用餐时段。",
    "会前来不及，散会后帮我留半小时吃饭。",
    "start_at end_at",
    lambda event_ref, duration_minutes: (
        event(event_ref, "meal")["end_at"],
        shift(event(event_ref, "meal")["end_at"], duration_minutes),
    ),
    "start_at/end_at 提供给用户，确认改期后再重查外卖。",
    sample={"event_ref": MEAL},
)
c(
    "manual_meal_window",
    "校验手填送达截止",
    "日历断联时核验手填时刻与演示时钟，保留未来的当日截止。",
    "不看日历，我手填今天十二点半送到。",
    "deliver_before",
    lambda as_of, deliver_before: manual_lunch(as_of, deliver_before),
    "将 deliver_before 传入外卖候选查询。",
)
c(
    "meal_gap_after_delivery",
    "截取送餐后的实际可用空档",
    "从预计送餐到会议开始，排除其间其它日程。",
    "饭到了以后，我能安心吃多久？",
    "slots",
    lambda eta_at, event_ref: free(eta_at, lunch(event_ref))
    if instant(eta_at) < instant(lunch(event_ref))
    else [],
    "slots[].start_at/end_at 用于展示可用餐区间。",
    sample={"event_ref": MEAL},
)
c(
    "meal_reminder",
    "预览收餐提醒",
    "从骑手的预计送达时刻倒推用户指定的提前提醒量。",
    "饭送到前五分钟提醒我取餐。",
    "remind_at",
    lambda eta_at, buffer_minutes: shift(eta_at, -buffer_minutes),
    "remind_at 交由本人提醒界面确认。",
    sample={"buffer_minutes": 5},
)
c(
    "lunch_days_ahead",
    "整理工作日订餐日期",
    "在所选周期过滤周末并要求当天有午间会议，用于团餐日程草稿。",
    "哪些工作日中午开会，要提前订餐？",
    "dates",
    lambda date, end_date: [
        str(d)
        for d in dates(date, end_date)
        if d.weekday() < 5 and any("-meal-" in r["event_ref"] for r in records(d))
    ],
    "用户选一个 dates 成员，再查当日单笔餐品。",
)
c(
    "group_meal_cap",
    "分摊多人午餐预算",
    "将整体预算按人数整分下取整，给出每人最高预算。",
    "两个人午休四十元，每个人最多点多少钱？",
    "estimate_fen",
    lambda budget_fen, servings: budget_fen // servings,
    "estimate_fen 可用作每人的候选 budget_fen。",
    sample={"budget_fen": 4000},
)
c(
    "meal_or_manual",
    "选择午餐日期来源",
    "根据当前绑定情况，给出日历推算或手填截止的下一动作。",
    "关闭日历以后怎么继续点午饭？",
    "plan_kind",
    lambda connected: "select_meal_event" if connected else "enter_delivery_deadline",
    "选择 select_meal_event 时查日期；否则提示手填 deliver_before。",
)
c(
    "meal_brief",
    "组装午餐筛选条件",
    "把会议缓冲、整笔午餐预算和对应事件整理成可复述条件。",
    "按我的午休会和四十元预算生成选餐条件。",
    "deliver_before budget_fen event_ref",
    lambda event_ref, buffer_minutes, budget_fen: (
        shift(lunch(event_ref), -buffer_minutes),
        budget_fen,
        event_ref,
    ),
    "将 deliver_before、budget_fen 传外卖查询；另选择公开 area_ref。",
    sample={"event_ref": MEAL, "budget_fen": 4000},
)


def manual_lunch(as_of, deadline):
    now, limit = instant(as_of), instant(deadline)
    if now.date() != limit.date() or limit <= now:
        raise ValueError("请填写演示当天尚未过去的送达时刻")
    return limit.isoformat()


# 出差行程与开售、售后、原单回显（13）。
c = section(
    [
        "app/scenes/travel.py:Constraints",
        "app/scenes/travel.py:_offers",
        "app/scenes/travel.py:_aftersale_details",
    ]
)


def trip(ref):
    row = event(ref, "trip")
    return row["start_at"][:10], row["destination_ref"], row["start_at"], ref


c(
    "trip_brief",
    "从会议提取差旅条件",
    "从已授权的出差会议读出日期、公开会场、截止时刻及事件号。",
    "把杭州那场会变成行程条件。",
    "date destination arrive_by event_ref",
    lambda event_ref: trip(event_ref),
    "date、destination、arrive_by、event_ref 传出行行程；destination 也可传 map.venue_estimate。",
)
c(
    "trip_constraints",
    "补全行程草稿",
    "为日历提取结果补入出发地和预算，使出行服务可进行比较。",
    "从上海出发，三百八预算，按日历安排。",
    "from_place destination date arrive_by budget_fen event_ref",
    lambda event_ref, from_place, budget_fen: (
        from_place,
        trip(event_ref)[1],
        trip(event_ref)[0],
        trip(event_ref)[2],
        budget_fen,
        event_ref,
    ),
    "将六个字段传行程草稿。真实创建前由场景生成 request_id 并校验本人引用。",
)
c(
    "arrival_margin",
    "评估会前签到时间",
    "按地图给定的到会场时间对比会议开始，求可用签到分钟。",
    "到会场以后还剩多少时间签到？",
    "delta_minutes",
    lambda event_ref, door_arrival: minutes(door_arrival, trip(event_ref)[2]),
    "delta_minutes < 0 时提示晚到并重比班次。",
)
c(
    "terminal_cutoff",
    "倒排抵达车站机场截止",
    "从会议开始扣除末段接驳与签到缓冲时间。",
    "需要提前十分钟签到，最晚几点下车？",
    "cutoff_at",
    lambda event_ref, travel_minutes, buffer_minutes: shift(
        trip(event_ref)[2], -travel_minutes - buffer_minutes
    ),
    "用 cutoff_at 筛出行候选 arrive_at。",
)
c(
    "boarding_alarm",
    "计算进站提醒",
    "从交通班次开车或起飞时间倒推乘客的进站提前量。",
    "车开前半小时提醒我进站。",
    "remind_at",
    lambda depart_at, buffer_minutes: shift(depart_at, -buffer_minutes),
    "以 remind_at 预览提醒，不据此预留或出票。",
    sample={"buffer_minutes": 30},
)
c(
    "return_earliest",
    "倒推返程最早出发",
    "从会议结束叠加回站通勤和安检缓冲，得返程最早班次时刻。",
    "会后回站还要二十五分钟，几点以后能坐车？",
    "ready_at",
    lambda event_ref, travel_minutes, buffer_minutes: shift(
        event(event_ref, "trip")["end_at"], travel_minutes + buffer_minutes
    ),
    "把 ready_at 作为返程班次 depart_at 下界。",
)
c(
    "same_day_ticket",
    "核对票务日期",
    "把班次出发时刻换算成本地日期并与会议日期比较。",
    "我查的票和出差是同一天吗？",
    "matches",
    lambda event_ref, depart_at: trip(event_ref)[0] == instant(depart_at).date().isoformat(),
    "matches 为假时复核日期，再查询出行。",
)
c(
    "sale_watch_window",
    "校验开售关注窗口",
    "判断机构开售时刻有无落在当前时间与用户关注截止之间。",
    "票开售时我的关注还有效吗？",
    "matches",
    lambda as_of, sale_at, expires_at: instant(as_of) <= instant(sale_at) < instant(expires_at),
    "若 matches 为真，将 sale_at 和 expires_at 交给出行提醒。",
    sample={"expires_at": DEMO_DAY + "T16:00:00+08:00"},
)
c(
    "watch_until_meeting",
    "限制候补关注期限",
    "取用户希望的失效时间与会议开始的较早值，避免会后继续关注。",
    "这趟候补最迟关注到开会就结束。",
    "expires_at",
    lambda event_ref, expires_at: min(instant(expires_at), instant(trip(event_ref)[2])).isoformat(),
    "将 expires_at 填出行关注草稿。",
)
c(
    "refund_deadline",
    "计算原票退改截止",
    "按演示票规基于班次出发前 30 分钟计算售后截止。",
    "按这张演示票的条款，几点前能退改？",
    "cutoff_at",
    lambda depart_at: shift(depart_at, -30),
    "把 cutoff_at 显示在原票售后预览，由出行服务重核。",
)
c(
    "trip_calendar_block",
    "预览出差占用窗口",
    "从所选去程出发延续到会议结束，生成个人日历占用预览。",
    "这次出差在日历里占哪一段？",
    "start_at end_at",
    lambda event_ref, depart_at: (
        instant(depart_at).isoformat(),
        window(depart_at, event(event_ref, "trip")["end_at"])[1].isoformat(),
    ),
    "展示 start_at/end_at，占用预览不代表出票或写日历。",
)
c(
    "travel_brief_text",
    "生成出行条件口述摘要",
    "将原会议地点、日期、到会场截止和预算转换成用户可核对的一句话。",
    "订票前先复述下我是去哪儿、什么时候到。",
    "digest",
    lambda event_ref,
    budget_fen: f"{trip(event_ref)[0]} 到{trip(event_ref)[1]}，{trip(event_ref)[2][11:16]} 前到场，预算 {budget_fen / 100:.2f} 元。",
    "把 digest 显示在比较卡标题，票款仍用原报价。",
)
c(
    "reschedule_diff",
    "找受改期影响的候选",
    "会场截止更新后，判断原预计到会时间是否从可行变不可行或相反。",
    "会议改时间后，原来选的车还可行吗？",
    "state",
    lambda old_start, arrive_by, door_arrival: reschedule(old_start, arrive_by, door_arrival),
    "按 state 刷新铁航对比卡，需买票时再核价。",
)


def reschedule(old, new, arrival):
    was, now = instant(arrival) <= instant(old), instant(arrival) <= instant(new)
    return {
        (True, True): "仍可按时到会",
        (False, False): "仍将迟到",
        (True, False): "改期后将迟到",
        (False, True): "改期后可按时到会",
    }[was, now]


# 生日提醒与用户发起的备礼准备（13）。
c = section(
    ["app/scenes/calendar.py:plan_reminders", "app/scenes/commerce.py:shop_quote"],
    permission="只读本人已关联的生日事件，备礼草稿需本人选择；采购、付款和存罐分别走原银行逐笔确认。",
)


def birth(ref):
    return event(ref, "occasion")["start_at"][:10]


c(
    "birthday_scan",
    "扫描未来生日",
    "检索今天至指定天数内的家庭生日，输出日期与事件版本。",
    "未来三十天家里谁过生日？",
    "items",
    lambda date, horizon_days: [
        r for r in scoped(dates(date, add_days(date, horizon_days))) if "-occasion-" in r["event_ref"]
    ],
    "将 items[].event_ref 用作 birthday_reminder 的 event_key。",
)
c(
    "next_anniversary",
    "求下次生日日期",
    "用种子生日的月日求本年度或下一年度最近生日。",
    "这次生日刚过，下次是几号？",
    "next_date",
    lambda date: occurrence(day(date)).isoformat(),
    "把 next_date 作为备礼计划的日期。",
)
c(
    "birthday_countdown",
    "计算生日倒计时",
    "计算指定日到下一次家庭生日之间的本地自然日数。",
    "离下次生日还有几天？",
    "days_left",
    lambda date: (occurrence(day(date)) - day(date)).days,
    "用 days_left 决定是否进入三十天提醒窗。",
)
c(
    "birthday_notice_day",
    "倒排备礼提醒日期",
    "从有效生日事件日期扣除本人要求的提前天数。",
    "在家人生日提前一周提醒我。",
    "next_date",
    lambda event_ref, lead_days: add_days(birth(event_ref), -lead_days),
    "以 next_date 预览提醒日期，event_ref 保留为去重键。",
    sample={"event_ref": BIRTH, "lead_days": 7},
)
c(
    "gift_order_deadline",
    "推算最晚备货日",
    "按物流承诺天数并留一天收货检查，倒推出发单日期。",
    "快递要三天，我最晚哪天下单保险？",
    "cutoff_at",
    lambda event_ref, lead_days: at(day(birth(event_ref)) - timedelta(days=lead_days + 1), 23, 59),
    "cutoff_at 用于筛选可按时送达的网购候选。",
    sample={"event_ref": BIRTH},
)
c(
    "gift_delivery_fit",
    "核对礼物到达日期",
    "将商品预计到达时刻换算本地日，核对不晚于生日当天。",
    "这件礼物能不能在生日当天前送到？",
    "matches",
    lambda event_ref, eta_at: instant(eta_at).date() <= day(birth(event_ref)),
    "matches 为假时回到网购重新筛配送。",
    sample={"event_ref": BIRTH},
)
c(
    "gift_missing_inputs",
    "找备礼计划缺项",
    "仅列出未给出的生日日期和正预算；日期已给出时检查格式。",
    "我妈快过生日了，做计划还缺什么？",
    "missing",
    lambda gift_date, budget_fen: gift_missing(gift_date, budget_fen),
    "对 missing 中的参数逐一追问后再准备采购。",
    sample={"gift_date": "", "budget_fen": 0},
)
c(
    "gift_search_brief",
    "组装备礼筛选条件",
    "生成生日、整笔采购预算及原事件号，便于跳转网购公开候选。",
    "生日和两百元预算都有，帮我整理选礼条件。",
    "date budget_fen target_ref",
    lambda event_ref, budget_fen: (birth(event_ref), positive_budget(budget_fen), event_ref),
    "date 用来比对预计收货日，budget_fen 用作网购价格上限。",
    sample={"event_ref": BIRTH, "budget_fen": 20000},
)
c(
    "gift_consent_route",
    "判读生日卡选择",
    "把准备、忽略或稍后提醒映射到草稿、关闭或延期；拒绝无效选项。",
    "这条生日提醒我先忽略。",
    "plan_kind",
    lambda decision: choice(
        decision, {"prepare": "gift_draft", "ignore": "dismiss_reminder", "later": "snooze_reminder"}
    ),
    "仅 gift_draft 展开预算和日期，其他选择不进入采购。",
    sample={"decision": "ignore"},
)
c(
    "gift_savings_daily",
    "计算日均备礼存款建议",
    "将预算按今天至生日的剩余存款日平均分摊，向上取整到分。",
    "要攒够礼物预算，每天大约存多少？",
    "estimate_fen",
    lambda date, event_ref, budget_fen: daily_saving(date, birth(event_ref), positive_budget(budget_fen)),
    "estimate_fen 仅作建议，实际转入心愿罐走原确认。",
    sample={"event_ref": BIRTH},
)
c(
    "birthday_repeat_filter",
    "过滤已提醒的生日",
    "在三十天窗口扫描生日后，排除已见原事件号。",
    "同一个生日别提醒两遍，还有哪些新的？",
    "items",
    lambda date, seen: [
        r
        for r in scoped(dates(date, add_days(date, 30)))
        if "-occasion-" in r["event_ref"] and r["event_ref"] not in seen
    ],
    "把新 items[].event_ref 作为提醒去重键。",
)
c(
    "occasion_chat_seed",
    "生成生日准备对话种子",
    "以原生日标题、日期生成用户点击准备后的对话内容。",
    "我点帮我准备后，会带上哪天的生日？",
    "message event_key",
    lambda event_ref: (birth(event_ref) + event(event_ref)["label"] + "，帮我准备一下", event_ref),
    "本人点击后把 message 交回原计划入口，event_key 关联来源。",
    sample={"event_ref": BIRTH},
)
c(
    "gift_weekend_cutoff",
    "推算工作日选礼期限",
    "先倒推备礼提前日，再遇周末前移至最近周五。",
    "商家周末休息，最晚哪个工作日联系？",
    "previous_date",
    lambda event_ref, lead_days: workday(day(birth(event_ref)) - timedelta(days=lead_days), -1),
    "将 previous_date 交给备礼提醒卡。",
    sample={"event_ref": BIRTH},
)


def gift_missing(value, budget):
    if value:
        day(value)
    return ([] if value else ["gift_date"]) + ([] if budget > 0 else ["budget_fen"])


def positive_budget(amount):
    if amount <= 0:
        raise ValueError("请先补充正数的本次预算")
    return amount


def daily_saving(start, end, amount):
    days = (day(end) - day(start)).days
    if days <= 0:
        raise ValueError("已到准备截止，请调整目标日期或核对现有预算")
    return (amount + days - 1) // days


def choice(key, choices):
    if key not in choices:
        raise ValueError("请选择：" + "、".join(choices))
    return choices[key]


# 已入账工资、提醒扫描与只读交接（14）。
c = section(
    ["app/scenes/calendar.py:plan_reminders", "app/scenes/common.py:remember"],
    fallback="缺少本人已入账流水则先查原银行回执；重复或已处理的原事件在提醒队列内跳过。",
    permission="仅用演示流水或事件作只读计算。提醒草稿没有资金权限；实际存罐、付款须回原银行确认及核身。",
)


def salary(category, direction, status):
    return category == "工资" and direction == "in" and status == "succeeded"


c(
    "wage_receipt_gate",
    "识别可提醒的工资流水",
    "同时检查工资分类、入账方向及成功状态。",
    "这笔流水能作为工资到账提醒吗？",
    "matches",
    salary,
    "matches 为真才用原流水 txn_no 生成工资提醒。",
)
c(
    "wage_notice_key",
    "绑定工资原流水",
    "将成功入账的工资映射到提醒键，拒绝未成功或非工资流水。",
    "工资卡上的提醒对应哪笔流水？",
    "event_key",
    lambda txn_no, category, direction, status: wage_key(txn_no, category, direction, status),
    "用返回的 event_key 对照已处理提醒。",
)
c(
    "wage_seen",
    "核对工资提醒重复",
    "判断该原流水号是否已经出现在已提醒列表。",
    "同一笔工资之前已经提醒过吗？",
    "matches",
    lambda txn_no, seen: txn_no in seen,
    "matches 为真时跳过原流水，不生成新建议。",
)
c(
    "wage_percentage",
    "按工资比例测算存罐额",
    "用用户给的工资百分比计算整分的建议金额。",
    "我想把工资的百分之十留作预算，是多少？",
    "estimate_fen",
    lambda amount_fen, percent: amount_fen * percent // 100,
    "将 estimate_fen 展示在预算建议，逐笔确认后才存入。",
)
c(
    "wage_reserve",
    "保留生活费后测算余款",
    "工资入账额扣除本人要保留的基本生活费，最低为零。",
    "先留两千元生活费，还能安排多少？",
    "estimate_fen",
    lambda amount_fen, reserve_fen: max(0, amount_fen - reserve_fen),
    "estimate_fen 作为建议上限。",
)
c(
    "wage_target_fit",
    "核对存罐意向与留存约束",
    "核对拟存金额加生活费是否超出本次工资额。",
    "这笔存罐建议会不会挤占生活费？",
    "matches",
    lambda amount_fen, reserve_fen, budget_fen: budget_fen > 0 and amount_fen >= reserve_fen + budget_fen,
    "matches 为假时降低拟存金额，真实余额由银行核验。",
)
c(
    "wage_month",
    "归属工资预算月份",
    "按成功入账时刻的东八区月份归档预算。",
    "这笔工资应该归到哪个月的预算？",
    "currency_month",
    lambda start_at: instant(start_at).strftime("%Y-%m"),
    "currency_month 传给生活费计划的周期字段。",
)
c(
    "salary_plan_gate",
    "预览工资提醒后的下一步",
    "按本人选择决定打开预算草稿或结束本次展示。",
    "我先看看工资提醒，不想现在存钱。",
    "plan_kind",
    lambda accepted: "open_budget_draft" if accepted else "dismiss_salary_notice",
    "只有 open_budget_draft 展示后续金额与来源，实际存罐需银行确认。",
)
c(
    "wage_notice_brief",
    "组装工资提醒内容",
    "由演示原流水和金额生成仅含必要信息的工资提醒文本。",
    "读一下这笔工资入账提醒。",
    "message event_key",
    lambda txn_no, amount_fen: (f"工资已到账 {amount_fen / 100:.2f} 元，是否查看生活费预算建议？", txn_no),
    "把 message 显示在用户端，用 event_key 查重。",
)
c(
    "notice_pending",
    "找尚未处理的提醒",
    "按输入事件队列顺序去重并剔除已处理键，可包含工资或生日。",
    "今天还有哪些未处理提醒？",
    "refs",
    lambda refs, seen: [k for k in dict.fromkeys(refs) if k not in seen],
    "返回 refs 可供提醒列表逐项展示。",
)
c(
    "snooze_notice",
    "预览提醒稍后再看",
    "在原定时刻基础上顺延指定分钟，仅生成新的本地提醒时刻。",
    "这条提醒延后十五分钟再看。",
    "remind_at",
    lambda as_of, duration_minutes: shift(as_of, duration_minutes),
    "将 remind_at 与原 event_key 一起保留。",
    sample={"duration_minutes": 15},
)
c(
    "notice_freshness",
    "判读提醒是否过时",
    "区分还未到提醒时间、可展示或已超过失效时刻。",
    "这条旧提醒还适合推送吗？",
    "state",
    lambda as_of, remind_at, expires_at: notice_state(as_of, remind_at, expires_at),
    "只有可展示状态才展开提醒卡。",
)
c(
    "notice_resolution",
    "判读提醒处理顺序",
    "综合处理标记、用户暂停与服务绑定，决定跳过、等待或允许扫描。",
    "我暂停以后再扫描，提醒会怎样？",
    "state",
    lambda acknowledged, paused, connected: "已处理"
    if acknowledged
    else ("规则暂停" if paused else ("等待重连" if not connected else "可以扫描")),
    "仅可以扫描状态进入本人提醒来源查询。",
)
c(
    "wage_split_remainder",
    "计算计划支出后的生活费余量",
    "将本月拟分配预算从本次收入扣除，给出剩余可安排金额或超配提示。",
    "我规划完这笔工资还剩多少可安排？",
    "estimate_fen matches",
    lambda amount_fen, budget_fen: (max(0, amount_fen - budget_fen), budget_fen <= amount_fen),
    "matches 为假时提示预算分配超额；余量仅作预览。",
)


def wage_key(txn, category, direction, status):
    if not salary(category, direction, status):
        raise ValueError("仅成功入账的工资可作预算提醒来源")
    return txn


def notice_state(now, start, end):
    if instant(end) <= instant(start):
        raise ValueError("失效时刻应晚于提醒开始")
    return (
        "未开始"
        if instant(now) < instant(start)
        else ("已过期" if instant(now) >= instant(end) else "可展示")
    )


# 账期与周期安排（14）。
c = section(
    ["app/scenes/utility_rules.py:_scan", "app/scenes/utility_rules.py:_notice"],
    permission="仅计算本地日期与规则预览；查询实际户号需公共支付关联，缴费、充值、签约由原银行逐笔确认。",
)
c(
    "month_bounds",
    "求当月账期边界",
    "根据日期算出所在月的第一天和最后一天。",
    "本月账期从哪天到哪天？",
    "start_date end_date",
    lambda date: (str(day(date).replace(day=1)), str(nth(day(date), 31))),
    "将 start_date、end_date 用在账期检索。",
)
c(
    "monthly_next",
    "推算下一次月度巡检",
    "从当前日含当天向前找固定扣查日，短月取最后一日。",
    "每月五日查账，下一次是哪天？",
    "next_date",
    lambda date, month_day: str(nth(day(date), month_day, int(nth(day(date), month_day) < day(date)))),
    "next_date 作为公共支付规则预览，不自动缴费。",
)
c(
    "monthly_previous",
    "回溯最近一次应查日",
    "求当前日及以前最近一次月度检查日期，支持跨年。",
    "最近一次应该巡检是哪天？",
    "previous_date",
    lambda date, month_day: str(nth(day(date), month_day, -int(nth(day(date), month_day) > day(date)))),
    "用 previous_date 核对已有巡检记录。",
)
c(
    "monthly_sequence",
    "展开窗口内巡检日期",
    "列出指定日期范围内所有月度检查日，包括短月修正。",
    "未来三个账期分别哪天提醒？",
    "dates",
    lambda date, end_date, month_day: [str(d) for d in dates(date, end_date) if d == nth(d, month_day)],
    "dates 可供规则预览逐项展示。",
)
c(
    "interval_next",
    "推算固定间隔的下次日期",
    "根据规则锚点与间隔，找不早于今天的第一个发生日。",
    "隔七天查一次水表，下次是哪天？",
    "next_date",
    lambda start_date, date, interval_days: add_days(
        start_date,
        max(0, ((day(date) - day(start_date)).days + interval_days - 1) // interval_days) * interval_days,
    ),
    "next_date 用在表计规则预览。",
)
c(
    "weekdays_in_period",
    "列出工作日办理日期",
    "仅按周一到周五过滤窗口内可安排的工作日，使用演示日历。",
    "这个账期哪些日期适合工作日办理？",
    "dates",
    lambda date, end_date: [str(d) for d in dates(date, end_date) if d.weekday() < 5],
    "dates 作为演示候选，节假日不在本地规则内。",
)
c(
    "month_workday_n",
    "找月内第几个工作日",
    "在所在月内按周一至周五计数，找第 N 个工作日。",
    "下个月第三个工作日是哪天？",
    "next_date",
    lambda date, workday_index: nth_workday(day(date), workday_index),
    "用 next_date 预览月内工作日规则。",
)
c(
    "weekend_roll_forward",
    "顺延周末办理",
    "遇到周六或周日，顺延到下一个周一；工作日保留。",
    "如果提醒落在周末，顺延到哪天？",
    "next_date",
    lambda date: workday(day(date), 1),
    "将 next_date 与原日期并列展示。",
)
c(
    "past_due_days",
    "计算待办逾期天数",
    "比较截止日期与核查日期，尚未过期时返回零。",
    "这笔待办拖了几天？",
    "days_left",
    lambda date, end_date: max(0, (day(date) - day(end_date)).days),
    "按 days_left 由大到小展示已逾期待办。",
)
c(
    "bill_cycle_key",
    "生成户号账期标识",
    "将规则、户号和合法账期拼成无歧义的本地展示键。",
    "同一户这个月的提醒怎么查重？",
    "request_key",
    lambda rule_ref, household_ref, period: period_key(rule_ref, household_ref, period),
    "用 request_key 在演示队列查重，实际机构原账单仍按原号处理。",
)
c(
    "period_rollover",
    "识别跨月刷新",
    "对比两个本地日期是否处在不同月份，以决定是否刷新本期账单。",
    "快进到下个月要重新查本期吗？",
    "matches",
    lambda start_date, end_date: day(start_date).replace(day=1) != day(end_date).replace(day=1),
    "matches 为真则由公共支付读取当前期的账单。",
)
c(
    "rule_due_today",
    "核对今日是否触发巡检",
    "结合月度巡检日和本人启停状态判定今日是否应执行检查。",
    "我设置每月五日，今天需要查账吗？",
    "matches",
    lambda date, month_day, paused: day(date) == nth(day(date), month_day) and not paused,
    "matches 为真时去公共支付查询，不直接扣款。",
)
c(
    "catchup_dates",
    "列出中断期间遗漏的巡检",
    "重连后从上次扫描的下一天起找漏过的月度巡检日。",
    "暂停期间错过哪些巡检？",
    "dates",
    lambda start_date, end_date, month_day: [
        str(d) for d in dates(start_date, end_date)[1:] if d == nth(d, month_day)
    ],
    "dates 仅供核对，恢复后按当前账期重新查询，历史提醒不自动付。",
)
c(
    "renewal_lead",
    "推算周期续期提示日",
    "将当前周期的最后一日往前移动指定天数，得到到期前提示。",
    "这个月结束前三天是哪天提醒？",
    "next_date",
    lambda date, lead_days: str(nth(day(date), 31) - timedelta(days=lead_days)),
    "将 next_date 用于预览周期预算或规则到期提醒。",
)


def nth_workday(d, n):
    days = [x for x in dates(str(d.replace(day=1)), str(nth(d, 31))) if x.weekday() < 5]
    if n > len(days):
        raise ValueError("本月没有这么多工作日")
    return str(days[n - 1])


def period_key(rule, household, period):
    if day(period + "-01").strftime("%Y-%m") != period or any("|" in x for x in (rule, household)):
        raise ValueError("请使用 YYYY-MM 账期，以及不含竖线的规则与户号引用")
    return "|".join([rule, household, period])
