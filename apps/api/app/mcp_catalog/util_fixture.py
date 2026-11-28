"""公共支付机构的冻结样例。月份、户号、余额及状态与场景代码的演示口径一致。"""

from calendar import monthrange
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
NOW = "2026-11-28T09:00:00+08:00"
ACCOUNTS = (
    {
        "household_ref": "HH-W",
        "institution_ref": "water",
        "masked_label": "家庭水费 · 尾号11",
        "billing_type": "postpaid",
    },
    {
        "household_ref": "HH-E",
        "institution_ref": "electric",
        "masked_label": "家庭电费 · 尾号11",
        "billing_type": "postpaid",
    },
    {
        "household_ref": "HH-P",
        "institution_ref": "electric",
        "masked_label": "家庭预付电表 · 尾号06",
        "billing_type": "prepaid",
        "meter_ref": "M06",
    },
)
METER = {
    "meter_ref": "M06",
    "household_ref": "HH-P",
    "balance_fen": 1600,
    "read_at": NOW,
    "denoms_fen": [3000, 5000],
    "max_balance_fen": 20000,
    "daily_limit": 3,
    "status": "active",
    "version": 1,
}


def instant(s):
    value = datetime.fromisoformat(s)
    if value.tzinfo is None:
        raise ValueError("时刻须含时区")
    return value.astimezone(TZ)


def stamp(d):
    return d.isoformat(timespec="seconds")


def month(period):
    d = datetime.strptime(period, "%Y-%m").replace(tzinfo=TZ)
    if d.strftime("%Y-%m") != period:
        raise ValueError("账期应为 YYYY-MM")
    return d


def shift(period, offset):
    d = month(period)
    y, m = divmod(d.year * 12 + d.month - 1 + offset, 12)
    return d.replace(year=y, month=m + 1).strftime("%Y-%m")


def binding(ref):
    for row in ACCOUNTS:
        if ref in (row["household_ref"], row.get("meter_ref", "-")) and ref != "-":
            return dict(row)
    raise ValueError("没有找到本人样例的已核户号或表号")


def meter(meter_ref):
    if meter_ref != METER["meter_ref"]:
        raise ValueError("表号与本人已核户号不匹配")
    return dict(METER)


def bills(household_ref, period, as_of=NOW):
    account = binding(household_ref)
    if household_ref != account["household_ref"]:
        raise ValueError("查账需要户号")
    first = month(period)
    if account["billing_type"] != "postpaid" or first > instant(as_of):
        return []
    water = account["institution_ref"] == "water"
    offset = (first.year - 2026) * 12 + first.month - 11
    return [
        {
            "bill_ref": ("W" if water else "E") + ("11" if period == "2026-11" else period),
            "household_ref": household_ref,
            "period": period,
            "version": 1,
            "due_at": stamp(first.replace(day=25, hour=23, minute=59)),
            "due_fen": (4200 if water else 8500) + (offset % 3) * (200 if water else 300),
            "status": "settled" if water and period == "2026-09" else "unpaid",
            "auto_debit_state": "accepted" if not water and period == "2026-09" else "none",
        }
    ]


def bill(bill_ref, revision="original"):
    if not bill_ref or bill_ref[0] not in "WE":
        raise ValueError("没有找到本人已出账单")
    period = "2026-11" if bill_ref[1:] == "11" else bill_ref[1:]
    matches = bills("HH-" + bill_ref[0], period)
    if not matches or matches[0]["bill_ref"] != bill_ref:
        raise ValueError("账单尚未开出或引用不匹配")
    if revision == "corrected":
        if bill_ref != "E11":
            raise ValueError("仅E11有更正夹具，其他账单请读取原版")
        return {**matches[0], "due_fen": 9200, "version": 2}
    return matches[0]


def household_period(period, as_of=NOW):
    return [b for row in ACCOUNTS for b in bills(row["household_ref"], period, as_of)]


def payable(status, auto_debit_state):
    return status == "unpaid" and auto_debit_state in {"none", "failed", "cancelled"}


def history(household_ref, period, months):
    return [b for i in range(months - 1, -1, -1) for b in bills(household_ref, shift(period, -i))]


def bill_draft(bill_ref, version, revision="original"):
    b = bill(bill_ref, revision)
    if version != b["version"] or not payable(b["status"], b["auto_debit_state"]):
        raise ValueError("账单版本过期、已结或代扣中；刷新原账单")
    return {"operation": "utility.pay", "item_ref": bill_ref, "item_version": version, "total_fen": b["due_fen"]}


def topup_draft(meter_ref, meter_version, denomination_fen):
    m = meter(meter_ref)
    if (
        m["version"] != meter_version
        or denomination_fen not in m["denoms_fen"]
        or m["balance_fen"] + denomination_fen > m["max_balance_fen"]
    ):
        raise ValueError("读数版本、允许面额或储值上限不匹配，请重新读取表计")
    return {"meter_ref": meter_ref, "version": meter_version, "denom_fen": denomination_fen}


def schedule(as_of, day):
    now = instant(as_of)
    p = now.strftime("%Y-%m")

    def slot(period):
        d = month(period)
        return d.replace(day=min(day, monthrange(d.year, d.month)[1]))

    when = slot(p)
    return stamp(when if when >= now else slot(shift(p, 1)))


def daily(as_of, scan_time):
    now = instant(as_of)
    when = now.replace(hour=int(scan_time[:2]), minute=int(scan_time[-2:]), second=0, microsecond=0)
    return stamp(when if when >= now else when + timedelta(days=1))


def validate_scope(scope_refs, kind):
    if len(set(scope_refs)) != len(scope_refs):
        raise ValueError("范围不能包含重复引用")
    expected = "prepaid" if kind == "low_balance" else "postpaid"
    if not scope_refs or any(binding(ref)["billing_type"] != expected for ref in scope_refs):
        raise ValueError("规则范围与计费类型不符")
    return list(scope_refs)


def min_denom(denoms_fen, predicate):
    choices = sorted(n for n in set(denoms_fen) if predicate(n))
    if not choices:
        raise ValueError("允许面额中没有符合要求的选项")
    return choices[0]


def cycle_total(period):
    return sum(b["due_fen"] for b in household_period(period) if payable(b["status"], b["auto_debit_state"]))
