"""户号、账期、表计、周期提醒和机构回执的离线演示目录。"""

from .ticket_catalogue import Registry
from . import util_fixture as f


def trend(household_ref, period):
    rows = f.history(household_ref, period, 2)
    if len(rows) != 2:
        raise ValueError("缺少两期可比账单")
    old, new = [b["due_fen"] for b in rows]
    return {"prior_fen": old, "current_fen": new, "delta_fen": new - old}


def largest(period):
    rows = [b for b in f.household_period(period) if f.payable(b["status"], b["auto_debit_state"])]
    if not rows:
        raise ValueError("本期没有可缴账单")
    return max(rows, key=lambda b: b["due_fen"])


def share(household_ref, period):
    bills = f.bills(household_ref, period)
    total = sum(b["due_fen"] for b in f.household_period(period))
    if not bills or not total:
        raise ValueError("本期没有可比较的账面金额")
    return bills[0]["due_fen"] * 10000 // total


def average(household_ref, period, months):
    rows = f.history(household_ref, period, months)
    if not rows:
        raise ValueError("此范围没有已出账期")
    return sum(b["due_fen"] for b in rows) // len(rows)


def age(read_at, as_of):
    diff = f.instant(as_of) - f.instant(read_at)
    if diff.total_seconds() < 0:
        raise ValueError("查询时刻应不早于记录发生时间")
    return int(diff.total_seconds() // 60)


def target(balance_fen, target_fen, denoms_fen, max_balance_fen):
    n = (
        0
        if balance_fen >= target_fen
        else f.min_denom(denoms_fen, lambda n: target_fen <= balance_fen + n <= max_balance_fen)
    )
    return {"denom_fen": n, "projected_balance_fen": balance_fen + n}


def topup_blockers(
    meter_state, pending, used_count, daily_limit, balance_fen, max_balance_fen, denoms_fen, denomination_fen
):
    checks = [
        (meter_state != "active", "METER_INACTIVE"),
        (pending, "TOPUP_PENDING"),
        (used_count >= daily_limit, "METER_DAILY_LIMIT"),
        (balance_fen + denomination_fen > max_balance_fen, "METER_BALANCE_LIMIT"),
        (denomination_fen not in denoms_fen, "INVALID_DENOM"),
    ]
    return [code for failed, code in checks if failed]


def rule(rule_id):
    if rule_id != "UR-demo":
        raise ValueError("未找到演示规则")
    return rule_id


def scope_ok(scope_refs, kind):
    try:
        f.validate_scope(scope_refs, kind)
    except ValueError:
        return False
    return True


def calendar_slots(as_of, day, months):
    slots = []
    for _ in range(months):
        slot = f.schedule(as_of, day)
        slots.append(slot)
        as_of = f.stamp(f.instant(slot) + f.timedelta(seconds=1))
    return slots


def tracking(operation, provider_state, order_id):
    expected = "settled" if operation == "utility.pay" else "credited"
    if provider_state not in ("pending", expected):
        raise ValueError("机构终态与原业务类型不匹配，查询原单")
    return {
        "order_id": order_id,
        "action": "poll_original"
        if provider_state == "pending"
        else "refresh_bill"
        if operation == "utility.pay"
        else "read_meter",
    }


params = {
    "revision": (
        "original",
        "样例选择 original（初始）或 corrected（仅E11更正为v2、9200分）。",
        {"optional": True, "enum": ["original", "corrected"]},
    ),
    "household_ref": ("HH-W", "家庭已核户号 HH-W（水）、HH-E（电）或 HH-P（预付表）。"),
    "ref": ("M06", "已绑定户号或表号。"),
    "institution_ref": ("electric", "服务机构 water 或 electric。", {"enum": ["water", "electric"]}),
    "billing_type": ("postpaid", "postpaid 后付或 prepaid 预付。", {"enum": ["postpaid", "prepaid"]}),
    "period": ("2026-11", "账期 YYYY-MM。"),
    "prior_period": ("2026-10", "用于同比较的上一账期 YYYY-MM。"),
    "as_of": (f.NOW, "本地查询时刻，带时区 ISO。"),
    "bill_ref": ("W11", "机构账单引用，如 W11 或 E11。"),
    "meter_ref": ("M06", "本人预付电表 M06。"),
    "bill_refs": (["W11", "E11"], "用户选中的账单引用列表。", {"minItems": 1, "maxItems": 24}),
    "months": (3, "回溯期数，含结束账期。", {"minimum": 1, "maximum": 24}),
    "version": (1, "账单、规则或表计的当前版本。", {"minimum": 1}),
    "expected_version": (1, "操作者此前读到的版本。", {"minimum": 1}),
    "meter_version": (1, "充值前最新表读数的版本。", {"minimum": 1}),
    "denomination_fen": (5000, "拟充值的固定面额，分。", {"minimum": 1}),
    "threshold_fen": (2000, "提醒阈值，人民币分。", {"minimum": 1, "maximum": 100000000}),
    "balance_fen": (1600, "最近实际读到的表计余额，分。", {"minimum": 0}),
    "max_balance_fen": (20000, "机构允许的最高储值余额，分。", {"minimum": 0}),
    "denoms_fen": (
        [3000, 5000],
        "机构允许的各个面额，单位分。",
        {"items": {"type": "integer", "minimum": 1}, "minItems": 1, "maxItems": 20},
    ),
    "budget_fen": (12000, "家庭本期可用于水电的预算，分。", {"minimum": 0}),
    "due_fen": (8500, "当前应缴额，分。", {"minimum": 0}),
    "corrected_fen": (9200, "更正后的机构应缴额，分。", {"minimum": 0}),
    "status": ("unpaid", "账单状态 unpaid/processing/settled。", {"enum": ["unpaid", "processing", "settled"]}),
    "auto_debit_state": (
        "none",
        "原机构代扣 none/accepted/failed/cancelled。",
        {"enum": ["none", "accepted", "failed", "cancelled"]},
    ),
    "due_at": ("2026-11-25T23:59:00+08:00", "机构账单截止时刻，带时区 ISO。"),
    "meter_state": ("active", "表计状态，例如 active 或 suspended。"),
    "used_count": (1, "本机构当日已提交充值次数。", {"minimum": 0}),
    "daily_limit": (3, "每表每日充值次数上限。", {"minimum": 1}),
    "pending": (False, "机构是否有待到账充值。"),
    "read_at": (f.NOW, "上次机构实际读数时刻，带时区 ISO。"),
    "target_fen": (6000, "希望充至的最低余额，分。", {"minimum": 0}),
    "daily_spend_fen": (400, "演示用户手填的日均消耗（分/日）。", {"minimum": 1}),
    "day": (5, "每月巡检日，短月份取月末。", {"minimum": 1, "maximum": 31}),
    "scan_time": ("09:00", "每日北京时间 HH:MM。", {"pattern": "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"}),
    "scope_refs": (
        ["HH-W", "HH-E"],
        "规则适用的本人户号或表号，按计费类型选择。",
        {"minItems": 1, "maxItems": 20},
    ),
    "request_id": ("demo-rule-monthly", "本次设置的幂等请求号。"),
    "rule_id": ("UR-demo", "模拟已有提醒规则引用。"),
    "rule_state": ("active", "提醒规则当前启停状态。", {"enum": ["active", "paused"]}),
    "connected": (True, "公共支付关联是否开启。"),
    "was_low": (False, "同一表号是否已在低余额提醒集合。"),
    "kind": ("monthly", "规则类型 monthly/low_balance。", {"enum": ["monthly", "low_balance"]}),
    "event_keys": (["utility.bill:E11"], "已查看过的提醒去重键。"),
    "submitted_at": (f.NOW, "机构受理时刻，带时区 ISO。"),
    "order_id": ("demo_utility_charge", "原银行订单引用，查单时沿用。"),
    "provider_state": (
        "pending",
        "机构状态 pending、settled 或 credited。",
        {"enum": ["pending", "settled", "credited"]},
    ),
    "bank_state": ("paid", "银行回执状态，与机构状态分开读取。"),
    "operation": ("utility.pay", "原订单的业务操作。", {"enum": ["utility.pay", "utility.topup"]}),
    "actual_balance_fen": (6600, "机构确认到账后的实际读数，分。", {"minimum": 0}),
    "source_ref": ("debit-demo", "原资金来源的脱敏引用。"),
    "retry_id": ("demo-rule-monthly", "重试沿用的请求号。"),
    "max_age_minutes": (30, "本地展示的新鲜度阈值（分钟）。", {"minimum": 0}),
    "next_due_at": ("2026-12-05T00:00:00+08:00", "已保存的下次规则扫描时间。"),
    "grace_days": (3, "用户希望提前提醒的天数。", {"minimum": 0, "maximum": 31}),
}
r = Registry("utility", params)
add = r.add
READ = "仅本人演示户号和脱敏资料；读取不会向银行发起支付。"
FUNDS = "仅输出测算/请求草案；实际扣款必须用实时账单或报价，经原场景 funding-sources、proposals 及 REQ-0009 逐笔确认核身。"
RULE = "提醒只在本人已关联的公共支付范围内设置；规则启停无支付权限，正式缴费/充值另行银行确认。"


def group(ctx, src, handoff, fallback, permission=READ):
    sources = ["app/scenes/" + s for s in src.split()]
    r.group(ctx, sources, handoff, fallback, permission)


group(
    "选择公共支付的已核户，A01/A10/A12",
    "utility_provider.py:accounts utility_provider.py:binding utility.py:list_accounts",
    "后付户将 household_ref 传给 utility.period_bills；预付户传 meter_ref 给 utility.meter_reading。",
    "未找到或非本人户号时停止，返回已核户号列表重选。",
)
add(
    "list_bindings",
    "列出本人已关联户号",
    "演示家庭都绑定了哪些水电户？",
    "",
    "accounts",
    "每户列出脱敏标签、计费类型和机构，预付户另含表号。",
    lambda: list(f.ACCOUNTS),
)
add(
    "resolve_binding",
    "识别户号或表号所属账户",
    "这个表号具体属于哪个家庭户？",
    "ref",
    "account",
    "返回与引用匹配的脱敏账户资料。",
    lambda ref: f.binding(ref),
)
add(
    "institution_accounts",
    "查同一机构下的不同户",
    "供电机构下面我有几种户？",
    "institution_ref",
    "accounts",
    "按机构过滤后付户、预付表，保留各自户号。",
    lambda institution_ref: [a for a in f.ACCOUNTS if a["institution_ref"] == institution_ref],
)
add(
    "billing_route",
    "判定查账还是查表计",
    "这个家庭电费是按账期缴还是按余额充？",
    "ref",
    "route",
    "返回查询类型及目标户号/表号。",
    lambda ref: {
        "kind": f.binding(ref)["billing_type"],
        "next_ref": f.binding(ref).get("meter_ref", f.binding(ref)["household_ref"]),
    },
)
add(
    "accounts_by_billing",
    "筛出指定计费类型的账户",
    "给我所有后付户，做月度巡检。",
    "billing_type",
    "scope_refs",
    "返回适合该计费类型的户号范围。",
    lambda billing_type: [a["household_ref"] for a in f.ACCOUNTS if a["billing_type"] == billing_type],
)
add(
    "verify_meter_owner",
    "核对表号与选中户关联",
    "防止充错，我选的户与表对应吗？",
    "household_ref meter_ref",
    "matched",
    "验证已知表号属于指定本人户号。",
    lambda household_ref, meter_ref: f.meter(meter_ref)["household_ref"]
    == f.binding(household_ref)["household_ref"],
    examples={"household_ref": "HH-P"},
)
add(
    "masked_receipt_label",
    "为确认界面选取脱敏户名",
    "确认前只给我显示脱敏户名。",
    "ref",
    "masked_label",
    "返回机构绑定清单上的遮盖标签。",
    lambda ref: f.binding(ref)["masked_label"],
)
add(
    "institution_mix",
    "汇总家庭机构与计费方式",
    "水务和供电各有几个后付和预付账户？",
    "",
    "counts",
    "按机构分别列出后付与预付账户数量。",
    lambda: {
        i: {
            k: sum(a["institution_ref"] == i and a["billing_type"] == k for a in f.ACCOUNTS)
            for k in ["postpaid", "prepaid"]
        }
        for i in ["water", "electric"]
    },
)
add(
    "meter_directory",
    "列举可查余额的电表",
    "我有哪些表可以查余额？",
    "",
    "meters",
    "只返回有表号的预付绑定和所属户。",
    lambda: [
        {"meter_ref": a["meter_ref"], "household_ref": a["household_ref"]} for a in f.ACCOUNTS if "meter_ref" in a
    ],
)
add(
    "scope_preview",
    "拆出混合选区的查账与查表任务",
    "我一次选几个户，先拆成查账和读表任务。",
    "scope_refs",
    "tasks",
    "每个所选户生成其正确的只读目标类型与引用。",
    lambda scope_refs: [
        {"kind": a["billing_type"], "ref": a.get("meter_ref", a["household_ref"])}
        for a in (f.binding(ref) for ref in dict.fromkeys(scope_refs))
    ],
    examples={"scope_refs": ["HH-W", "HH-P"]},
)

group(
    "查询各期已出账单，A10/A11",
    "utility_provider.py:bills utility_provider.py:bill_view utility.py:list_bills",
    "取 bill_ref、version、due_fen 再交 utility.prepare_bill_payment；确认前重查账单原版本。",
    "未来账期或预付户返回空账单；格式错误修正账期，预付户转查表。",
)
add(
    "period_bills",
    "查询一户某账期是否出账",
    "家里水费11月账单出了吗？",
    "household_ref period as_of",
    "bills",
    "返回已出账项，含 bill_ref、version、应缴额及截止时间。",
    f.bills,
)
add(
    "bill_detail",
    "按账单引用查机构明细",
    "打开 W11 账单明细。",
    "bill_ref revision",
    "bill",
    "返回本人该账单金额、版本、机构代扣和销账状态。",
    f.bill,
)
add(
    "period_overview",
    "合并当月家庭水电账单",
    "当月水费和电费一起列给我。",
    "period as_of",
    "bills",
    "合并两家后付户的账单，预付户无应缴账单。",
    f.household_period,
)
add(
    "bill_history",
    "回溯单户连续账期",
    "近三期水费按月份列一下。",
    "household_ref period months",
    "history",
    "从较早月份到结束账期排列已出账项。",
    f.history,
)
add(
    "find_period_gaps",
    "识别请求范围内尚无账单的月份",
    "回看这几个月，有没有还没出账的月份？",
    "household_ref period months",
    "missing_periods",
    "列出冻结样例当前时点无账单的账期。",
    lambda household_ref, period, months: [
        p for p in (f.shift(period, -i) for i in range(months - 1, -1, -1)) if not f.bills(household_ref, p)
    ],
    examples={"period": "2026-12"},
)
add(
    "previous_period",
    "取得上一账期以供对照",
    "2027年1月的上一账期是哪期？",
    "period",
    "prior_period",
    "从给定年月回退一个自然月。",
    lambda period: f.shift(period, -1),
    examples={"period": "2027-01"},
)
add(
    "next_period_open",
    "计算下一账期最早出账点",
    "下个月什么时候开始查账？",
    "period",
    "opens_at",
    "下一账期第一天北京时间零时。",
    lambda period: f.stamp(f.month(f.shift(period, 1))),
)
add(
    "days_to_due",
    "计算离账单截止的自然日数",
    "离水费截止还有几天？",
    "bill_ref as_of",
    "days",
    "按北京时间日期计算，负数表示截止日已过。",
    lambda bill_ref, as_of: (f.instant(f.bill(bill_ref)["due_at"]).date() - f.instant(as_of).date()).days,
)
add(
    "due_reminder_time",
    "倒推提前提醒账单的日期时间",
    "我想在缴费截止前三天提醒。",
    "due_at grace_days",
    "remind_at",
    "按原截止时刻减去提前天数，供日历设置。",
    lambda due_at, grace_days: f.stamp(f.instant(due_at) - f.timedelta(days=grace_days)),
)
add(
    "bill_ownership",
    "校验账单是否属于选中的户",
    "这笔账单确实是我选的水费户吗？",
    "bill_ref household_ref",
    "matches",
    "核对账单归属而非按账单金额猜测。",
    lambda bill_ref, household_ref: f.bill(bill_ref)["household_ref"] == f.binding(household_ref)["household_ref"],
)

group(
    "家庭金额汇总与预算，A10",
    "utility_provider.py:bills utility_provider.py:payable",
    "将选中的 bill_ref 单独交给 utility.prepare_bill_payment；合计仅作预算，本工具不合并支付。",
    "空账期没有待缴额；历史已销账和代扣中的项目不纳入待办总额。",
)
add(
    "period_payable_total",
    "汇总账期内仍可主动缴费的金额",
    "11月需要我主动缴的水电费合计多少？",
    "period",
    "payable_fen",
    "仅合计 unpaid 且原机构允许付款的金额，单位分。",
    f.cycle_total,
)
add(
    "selected_subtotal",
    "小计指定且互异的待缴账单",
    "我只选这两笔，先给我小计。",
    "bill_refs",
    "subtotal_fen",
    "重复引用只计一次，任何不可缴账单均拒绝计入。",
    lambda bill_refs: sum(
        f.bill_draft(ref, f.bill(ref)["version"])["total_fen"] for ref in dict.fromkeys(bill_refs)
    ),
)
add(
    "budget_remainder",
    "计算水电预算缴费后的余额",
    "用本月家庭预算扣掉待缴费用，还剩多少？",
    "period budget_fen",
    "remaining_fen",
    "家庭预算减本期可缴账单总额。",
    lambda period, budget_fen: budget_fen - f.cycle_total(period),
)
add(
    "period_change",
    "计算两期家庭待缴额变化",
    "本期家庭待缴额比上期多了多少？",
    "period prior_period",
    "delta_fen",
    "两期待缴额之差，正为增加，分。",
    lambda period, prior_period: f.cycle_total(period) - f.cycle_total(prior_period),
)
add(
    "household_trend",
    "对比一户相邻两期账面金额",
    "这个水费户环比是涨还是降？",
    "household_ref period",
    "trend",
    "列原期、本期金额和差值，分。",
    lambda household_ref, period: trend(household_ref, period),
)
add(
    "largest_line",
    "定位账期内金额最高的待缴项",
    "水电里哪笔待缴最大？",
    "period",
    "largest",
    "从可缴账单中按 due_fen 取最大项。",
    lambda period: largest(period),
)
add(
    "utility_share",
    "估算某户占家庭账面金额比例",
    "水费占这一期水电总额的多少？",
    "household_ref period",
    "basis_points",
    "以万分比为整数口径，10000代表100%。",
    lambda household_ref, period: share(household_ref, period),
)
add(
    "recent_average",
    "计算单户多期平均账面金额",
    "用最近三个月水费估个平均数。",
    "household_ref period months",
    "average_fen",
    "按已有各期账面金额取整分均值。",
    lambda household_ref, period, months: average(household_ref, period, months),
)
add(
    "arrears_queue",
    "按截止时刻排列逾期未缴项",
    "哪些账单过期了还没缴，先处理哪笔？",
    "household_ref period months as_of",
    "overdue",
    "回溯已出账单，仅列逾期可主动办理项。",
    lambda household_ref, period, months, as_of: sorted(
        [
            b
            for b in f.history(household_ref, period, months)
            if f.payable(b["status"], b["auto_debit_state"]) and f.instant(as_of) > f.instant(b["due_at"])
        ],
        key=lambda b: b["due_at"],
    ),
)
add(
    "affordable_lines",
    "筛选预算覆盖的单笔账单",
    "我的余额只够办一笔，分别哪些能付？",
    "period budget_fen",
    "choices",
    "独立比较每一笔可缴账单金额与预算，返回候选。",
    lambda period, budget_fen: [
        b
        for b in f.household_period(period)
        if f.payable(b["status"], b["auto_debit_state"]) and b["due_fen"] <= budget_fen
    ],
)
group(
    "账单更正与代扣冲突，A11/A19",
    "utility_provider.py:payable utility_provider.py:resolve utility_provider.py:execute",
    "若须刷新，则按原 bill_ref 重新获取 version 和 due_fen；已受理时转查原单。",
    "代扣已受理或已销账须停止主动缴费；新版本必须重新确认。",
    FUNDS,
)
add(
    "can_pay",
    "判定账单是否允许主动缴费",
    "原机构代扣失败后，我还能自己交吗？",
    "status auto_debit_state",
    "payable",
    "仅未缴且代扣未发起、失败或取消可付。",
    f.payable,
    examples={"auto_debit_state": "failed"},
)
add(
    "autodebit_route",
    "选择原机构代扣跟踪或主动办理",
    "电费已有代扣受理，接下来走哪条路？",
    "auto_debit_state",
    "next_step",
    "accepted 转跟踪原代扣，其他允许状态重查原账单。",
    lambda auto_debit_state: "track_existing_debit" if auto_debit_state == "accepted" else "read_latest_bill",
    examples={"auto_debit_state": "accepted"},
)
add(
    "settlement_route",
    "从账单状态区分未缴受理和销账",
    "这张账单写着处理中，要再交一次吗？",
    "status",
    "next_step",
    "unpaid 重查可付，processing 查原单，settled 展示已结。",
    lambda status: {"unpaid": "check_payability", "processing": "track_original", "settled": "show_closed"}[
        status
    ],
    examples={"status": "processing"},
)
add(
    "bill_version_guard",
    "比对确认卡与当前账单版本",
    "先前的 v1 确认卡还能用吗？",
    "version expected_version",
    "stale",
    "版本不一致须重新取账单并确认。",
    lambda version, expected_version: version != expected_version,
    examples={"version": 2},
)
add(
    "correction_diff",
    "展示账单更正前后的金额差",
    "85元更正到92元，多了多少？",
    "due_fen corrected_fen",
    "change",
    "返回原金额、更正金额与变化分值。",
    lambda due_fen, corrected_fen: {
        "previous_fen": due_fen,
        "current_fen": corrected_fen,
        "delta_fen": corrected_fen - due_fen,
    },
)
add(
    "preview_correction",
    "预演账单更正后的待确认资料",
    "模拟把 E11 更正为92元，确认卡要怎么换？",
    "bill_ref corrected_fen",
    "corrected_preview",
    "仅返回带前后版本的模拟更正，原机构账单保持由场景维护。",
    lambda bill_ref, corrected_fen: {
        **f.bill(bill_ref),
        "due_fen": corrected_fen,
        "version": f.bill(bill_ref)["version"] + 1,
        "previous_version": f.bill(bill_ref)["version"],
    },
    examples={"bill_ref": "E11"},
)
add(
    "confirmation_changed",
    "识别金额或版本变化导致旧确认失效",
    "哪怕改了金额没改版本，也应重新确认吗？",
    "version expected_version due_fen corrected_fen",
    "requires_new_confirmation",
    "预览金额或版本变化均要求回到原行程重核。",
    lambda version, expected_version, due_fen, corrected_fen: version != expected_version
    or due_fen != corrected_fen,
)
add(
    "historical_exclusions",
    "解释哪些历史账单应排除",
    "9月份的水电为什么不重复缴？",
    "period",
    "excluded",
    "列不可主动付款的账单及原代扣/销账状态。",
    lambda period: [
        {"bill_ref": b["bill_ref"], "status": b["status"], "auto_debit_state": b["auto_debit_state"]}
        for b in f.household_period(period)
        if not f.payable(b["status"], b["auto_debit_state"])
    ],
    examples={"period": "2026-09"},
)
add(
    "prepare_bill_payment",
    "准备单张已核账单的银行办理参数",
    "只准备交 W11，先让我确认。",
    "bill_ref version revision",
    None,
    {
        "operation": "银行业务标识 utility.pay。",
        "item_ref": "原账单号，映射为银行 ref。",
        "item_version": "原账单版本，映射为 ref_version。",
        "total_fen": "单张账单待缴额，分。",
    },
    f.bill_draft,
    handoff="item_ref→GET /api/scene/funding-sources 的 ref；正式账单的 item_ref/item_version→proposals 的 ref/ref_version，选择 source_ref 后逐笔核身。",
)
add(
    "bill_business_key",
    "计算同一账单不同报价的业务身份",
    "重复查询账单后，怎么知道还是同一笔缴费？",
    "bill_ref",
    "business_key",
    "返回 utility.pay:原账单号，供对账比对。",
    lambda bill_ref: "utility.pay:" + f.bill(bill_ref)["bill_ref"],
)

group(
    "预付电表读数和预算，A12",
    "utility_provider.py:meter utility_provider.py:meter_view utility.py:get_meter",
    "沿同一 meter_ref 传 version 给充值报价；balance_fen 可送给 utility.low_balance。",
    "未找到本人的表号时重选；读数陈旧应重新查表，预算测算不代表实际余额。",
)
add(
    "meter_reading",
    "查预付表最近机构读数",
    "看看 M06 实际余额、读数时间及版本。",
    "meter_ref",
    "meter",
    "含表号、户号、实测余额、允许面额、版本与时间。",
    f.meter,
)
add(
    "low_balance",
    "判断是否低于用户阈值",
    "表里16元，按20元阈值要提醒吗？",
    "balance_fen threshold_fen",
    "below_threshold",
    "严格小于阈值时为真，等于不提醒。",
    lambda balance_fen, threshold_fen: balance_fen < threshold_fen,
)
add(
    "threshold_shortfall",
    "量化距低余额恢复线的差额",
    "离恢复到20元还缺几元？",
    "balance_fen threshold_fen",
    "shortfall_fen",
    "达到阈值还差的最少金额，分。",
    lambda balance_fen, threshold_fen: max(0, threshold_fen - balance_fen),
)
add(
    "storage_headroom",
    "查表内还能存入多少",
    "M06 距最高储值还有多少空间？",
    "balance_fen max_balance_fen",
    "headroom_fen",
    "储值上限减当前实际余额，分。",
    lambda balance_fen, max_balance_fen: max(0, max_balance_fen - balance_fen),
)
add(
    "reading_age",
    "计算当前读数已过去的分钟数",
    "这个余额是多久前读取的？",
    "read_at as_of",
    "age_minutes",
    "查询时刻与读数时刻的分钟差。",
    lambda read_at, as_of: age(read_at, as_of),
)
add(
    "reading_freshness",
    "按指定时限检查是否要重查读数",
    "超过30分钟的表读数要刷新吗？",
    "read_at as_of max_age_minutes",
    "refresh_required",
    "读数年龄超过用户指定阈值须刷新。",
    lambda read_at, as_of, max_age_minutes: age(read_at, as_of) > max_age_minutes,
)
add(
    "days_covered",
    "估计余额可覆盖的整天数",
    "按我填的每天4元，目前余额能撑几天？",
    "balance_fen daily_spend_fen",
    "covered_days",
    "假设日均消耗稳定，以整数天向下取整。",
    lambda balance_fen, daily_spend_fen: balance_fen // daily_spend_fen,
)
add(
    "threshold_crossing",
    "推算均匀消耗下触及低余额的日期",
    "按每天4元，哪天会首次低于提醒线？",
    "balance_fen threshold_fen daily_spend_fen read_at",
    "estimated_cross_at",
    "使用每日一次消耗假设，返回首次低于阈值的估计时刻。",
    lambda balance_fen, threshold_fen, daily_spend_fen, read_at: f.stamp(
        f.instant(read_at) + f.timedelta(days=max(0, (balance_fen - threshold_fen) // daily_spend_fen + 1))
    ),
    examples={"balance_fen": 4200},
)
add(
    "denomination_list",
    "列机构允许的固定充值面额",
    "这只表接受哪几档充值？",
    "meter_ref",
    "denoms_fen",
    "返回机构固定面额列表，单位分。",
    lambda meter_ref: f.meter(meter_ref)["denoms_fen"],
)
add(
    "meter_state_check",
    "判断表计服务状态是否支持充值",
    "暂停服务的表能发起充值吗？",
    "meter_state",
    "active_for_topup",
    "状态为 active 时才可继续核验其他条件。",
    lambda meter_state: meter_state == "active",
    examples={"meter_state": "suspended"},
)

group(
    "充值硬限与固定面额选择，A12/A19",
    "utility_provider.py:_check_topup utility_provider.py:topup_quote",
    "从合规面额中选 denomination_fen，并将 meter_ref、meter_version 传 utility.prepare_topup。",
    "有挂单查原单；不支持面额、超上限或超次数时停止报价。",
    FUNDS,
)
add(
    "denomination_check",
    "校验所选金额是否机构允许面额",
    "能不能给这只表充40元？",
    "denoms_fen denomination_fen",
    "supported",
    "所选分值精确属于固定面额清单才为真。",
    lambda denoms_fen, denomination_fen: denomination_fen in denoms_fen,
    examples={"denomination_fen": 4000},
)
add(
    "ceiling_check",
    "判断选定面额是否超过储值上限",
    "充完50元会超机构最高余额吗？",
    "balance_fen max_balance_fen denomination_fen",
    "exceeds_limit",
    "充值后余额严格大于上限才超限。",
    lambda balance_fen, max_balance_fen, denomination_fen: balance_fen + denomination_fen > max_balance_fen,
)
add(
    "available_denominations",
    "按储值上限筛可充面额",
    "我接近余额上限，现在还能充哪一档？",
    "balance_fen max_balance_fen denoms_fen",
    "available_fen",
    "返回充值后不会超额的面额。",
    lambda balance_fen, max_balance_fen, denoms_fen: sorted(
        {n for n in denoms_fen if balance_fen + n <= max_balance_fen}
    ),
    examples={"balance_fen": 16200},
)
add(
    "budget_denominations",
    "按本次支出预算筛面额",
    "我这次最多想花40元，可以充多少？",
    "budget_fen denoms_fen",
    "within_budget_fen",
    "返回不高于本次预算的允许面额。",
    lambda budget_fen, denoms_fen: sorted({n for n in denoms_fen if n <= budget_fen}),
    examples={"budget_fen": 4000},
)
add(
    "minimum_restore",
    "选使余额恢复到阈值的最低一档",
    "用最小面额把余额补回提醒线。",
    "balance_fen threshold_fen denoms_fen max_balance_fen",
    "recommended_fen",
    "若已恢复则为0，否则选择合规最小面额。",
    lambda balance_fen, threshold_fen, denoms_fen, max_balance_fen: 0
    if balance_fen >= threshold_fen
    else f.min_denom(denoms_fen, lambda n: threshold_fen <= balance_fen + n <= max_balance_fen),
)
add(
    "target_topup",
    "寻找单次达到目标余额的最低合规档",
    "我想让表里至少剩60元，充哪档？",
    "balance_fen target_fen denoms_fen max_balance_fen",
    "target_choice",
    "返回所选面额与预计余额，若已达标则无须充值。",
    lambda balance_fen, target_fen, denoms_fen, max_balance_fen: target(
        balance_fen, target_fen, denoms_fen, max_balance_fen
    ),
)
add(
    "daily_quota",
    "计算当日剩余可充次数",
    "今天还能给这只表充几次？",
    "used_count daily_limit",
    "remaining_count",
    "每日限次减当日提交次数，最小为零。",
    lambda used_count, daily_limit: max(0, daily_limit - used_count),
)
add(
    "next_quota_reset",
    "计算当日充值计数窗口结束时刻",
    "用完次数后什么时候进入新一天？",
    "as_of",
    "reset_at",
    "下一个北京时间自然日零时。",
    lambda as_of: f.stamp(
        (f.instant(as_of) + f.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    ),
)
add(
    "pending_guard",
    "识别充值到账前的重复申请",
    "上笔充值没到账，再充一笔行吗？",
    "pending",
    "route",
    "有待入账单返回 poll_original，否则检查充值硬限。",
    lambda pending: "poll_original" if pending else "check_limits",
    examples={"pending": True},
)
add(
    "topup_precheck",
    "筛查本次充值失败的具体原因",
    "一次检查状态、面额、次数和余额上限。",
    "meter_state pending used_count daily_limit balance_fen max_balance_fen denoms_fen denomination_fen",
    "blockers",
    "返回影响本笔报价的原因码列表，无阻碍为空。",
    lambda **k: topup_blockers(**k),
    examples={"used_count": 3, "balance_fen": 19000},
)

group(
    "充值报价与余额核对，A12",
    "utility_provider.py:topup_quote utility_provider.py:resolve utility_provider.py:reconcile utility.py:topup_quote",
    "向 POST /api/scene/utility/topup-quotes 提交 meter_ref/version/denom_fen，再用返回的实际 quote_ref/version 经银行确认。",
    "预计余额不作到账依据；读数版本变化重新报价，有挂单查原单。",
    FUNDS,
)
add(
    "prepare_topup",
    "准备固定面额机构报价请求",
    "M06 充50元，帮我准备报价参数。",
    "meter_ref meter_version denomination_fen",
    None,
    {
        "meter_ref": "核对后的本人表号。",
        "version": "提交报价使用的读数版本。",
        "denom_fen": "机构接受的固定面额，分。",
    },
    f.topup_draft,
)
add(
    "project_balance",
    "计算充值后的预计余额",
    "表里16元充50元预计有多少？",
    "balance_fen denomination_fen",
    "projected_balance_fen",
    "仅预计读数，尚未机构到账。",
    lambda balance_fen, denomination_fen: balance_fen + denomination_fen,
)
add(
    "credit_variance",
    "对比实际到账余额与报价预测",
    "机构显示的最新余额与预计66元差多少？",
    "balance_fen denomination_fen actual_balance_fen",
    "variance_fen",
    "实际读数减预计余额，单位分。",
    lambda balance_fen, denomination_fen, actual_balance_fen: actual_balance_fen - balance_fen - denomination_fen,
)
add(
    "credited_increment",
    "由前后实测读数核算净增额",
    "根据两次实际读数，这次净增了多少？",
    "balance_fen actual_balance_fen",
    "net_credit_fen",
    "后一次机构读数减前一次读数。",
    lambda balance_fen, actual_balance_fen: actual_balance_fen - balance_fen,
)
add(
    "topup_intent_key",
    "定位同表并发充值的互斥范围",
    "另一台设备同时充这只表，如何找相同目标？",
    "meter_ref",
    "intent_key",
    "返回 utility.topup:表号，对应同表资金意向。",
    lambda meter_ref: "utility.topup:" + f.meter(meter_ref)["meter_ref"],
)
add(
    "read_version_guard",
    "检查充值报价的读数是否过期",
    "准备确认时读数版本变了，还能付吗？",
    "meter_version version",
    "requote",
    "读取版本与报价版本不同，须重新询价。",
    lambda meter_version, version: meter_version != version,
)
add(
    "threshold_recovery",
    "判断实际到账后是否解除低余额标记",
    "充完之后实际余额够了吗，能清除低余额标记吗？",
    "actual_balance_fen threshold_fen was_low",
    "clear_prior_alert",
    "此前已提醒且实际余额回到阈值或以上才解除。",
    lambda actual_balance_fen, threshold_fen, was_low: was_low and actual_balance_fen >= threshold_fen,
    examples={"was_low": True},
)
add(
    "credit_poll_at",
    "计算机构样例首次到账核对点",
    "刚提交充值，最早何时复查机构回执？",
    "submitted_at",
    "poll_at",
    "本地机构样例受理后一分钟开始处理到账。",
    lambda submitted_at: f.stamp(f.instant(submitted_at) + f.timedelta(minutes=1)),
)
add(
    "receipt_balance_visibility",
    "判断何时可展示实际余额",
    "状态受理中能把预计金额写成已到账吗？",
    "provider_state",
    "display_mode",
    "只有 credited 展示机构实际读数，其他状态保持预计/待查。",
    lambda provider_state: "actual_reading" if provider_state == "credited" else "pending_reading",
)
add(
    "topup_extra_days",
    "估算充值增加的使用天数",
    "充50元后按每天4元能比原来多用几整天？",
    "balance_fen denomination_fen daily_spend_fen",
    "extra_days",
    "按用户填报的固定日耗估计，比较充值前后完整天数。",
    lambda balance_fen, denomination_fen, daily_spend_fen: (balance_fen + denomination_fen) // daily_spend_fen
    - balance_fen // daily_spend_fen,
)
group(
    "设置周期与低余额提醒，A13",
    "utility_rules.py:_validate_scopes utility_rules.py:_next utility_rules.py:create utility_rules.py:update",
    "规则创建请求体 POST /api/scene/utility/rules；修改时 rule_id 入路径，expected_version 入 PATCH 请求体。",
    "月度范围只接受后付户，低余额只接受预付户或表；范围不符或版本冲突时先重选/刷新。",
    RULE,
)
add(
    "monthly_rule_draft",
    "组装月度后付查账规则",
    "每月5日查已绑定的水费和电费。",
    "scope_refs day request_id",
    "body",
    "包含有效范围和 monthly 触发器的规则创建请求体。",
    lambda scope_refs, day, request_id: {
        "scope_refs": f.validate_scope(scope_refs, "monthly"),
        "trigger": {"type": "monthly", "day": day},
        "request_id": request_id,
    },
)
add(
    "balance_rule_draft",
    "组装低余额定时扫描规则",
    "每天早九点查表，低于20元提醒。",
    "scope_refs threshold_fen scan_time request_id",
    "body",
    "包含有效范围和 low_balance/threshold_fen/scan_time。",
    lambda scope_refs, threshold_fen, scan_time, request_id: {
        "scope_refs": f.validate_scope(scope_refs, "low_balance"),
        "trigger": {"type": "low_balance", "threshold_fen": threshold_fen, "scan_time": scan_time},
        "request_id": request_id,
    },
    examples={"scope_refs": ["M06"]},
)
add(
    "scope_check",
    "验证规则范围与计费类型",
    "月度查账能不能把预付表也放进去？",
    "scope_refs kind",
    "valid",
    "检查重复项、本人绑定与计费类型是否一致。",
    lambda scope_refs, kind: scope_ok(scope_refs, kind),
)
add(
    "next_monthly_scan",
    "推算月度首次巡检时刻",
    "每月31日巡检，短月份约在哪天？",
    "as_of day",
    "next_due_at",
    "短月取月末，已过本月触发点则进入下月。",
    f.schedule,
    examples={"as_of": "2027-02-01T00:00:00+08:00", "day": 31},
)
add(
    "next_daily_scan",
    "推算下一次读表时刻",
    "早上九点当日已过，下次几点查？",
    "as_of scan_time",
    "next_due_at",
    "返回今日或次日指定时刻。",
    f.daily,
    examples={"as_of": "2026-11-28T10:00:00+08:00"},
)
add(
    "pause_rule",
    "准备暂停提醒规则",
    "出差期间先暂停家庭水电提醒。",
    "rule_id expected_version",
    "update",
    "对应原规则的暂停补丁和规则引用。",
    lambda rule_id, expected_version: {
        "rule_id": rule(rule_id),
        "patch": {"state": "paused", "expected_version": expected_version},
    },
)
add(
    "resume_rule",
    "准备恢复并立即巡查规则",
    "重新开启之前暂停的水电提醒。",
    "rule_id expected_version as_of",
    "resume",
    "恢复补丁及预计立即重查的当前时点。",
    lambda rule_id, expected_version, as_of: {
        "rule_id": rule(rule_id),
        "patch": {"state": "active", "expected_version": expected_version},
        "recheck_at": f.stamp(f.instant(as_of)),
    },
)
add(
    "retune_threshold",
    "调整预付表低余额阈值",
    "把余额提醒从20元改成30元。",
    "rule_id expected_version threshold_fen scan_time",
    "update",
    "保留扫描时间、替换阈值，输出版本化规则补丁。",
    lambda rule_id, expected_version, threshold_fen, scan_time: {
        "rule_id": rule(rule_id),
        "patch": {
            "expected_version": expected_version,
            "trigger": {"type": "low_balance", "threshold_fen": threshold_fen, "scan_time": scan_time},
        },
    },
    examples={"threshold_fen": 3000},
)
add(
    "reschedule_monthly",
    "调整每月查账日",
    "把每月巡检挪到发薪后的八号。",
    "rule_id expected_version day",
    "update",
    "仅修改 monthly 触发器，保留原规则引用。",
    lambda rule_id, expected_version, day: {
        "rule_id": rule(rule_id),
        "patch": {"expected_version": expected_version, "trigger": {"type": "monthly", "day": day}},
    },
    examples={"day": 8},
)
add(
    "rule_retry_identity",
    "判断创建重试是否沿用原请求号",
    "网络闪断，创建提醒重试是否用了同一个请求号？",
    "request_id retry_id",
    "same_request",
    "同号时仍须由原接口核对请求内容。",
    lambda request_id, retry_id: request_id == retry_id,
)

group(
    "演示时钟扫描和提醒去重，A10/A12/A13",
    "utility_rules.py:_scan utility_rules.py:_notice utility_rules.py:tick",
    "月度提醒用 bill_ref 重查，低余额提醒用 meter_ref/version 重查；只有所选业务进入银行。",
    "暂停/断联时跳过扫描；重连按当前期或当前读数核对，重复事件沿用去重键。",
    RULE,
)
add(
    "scan_due",
    "判断此刻是否该执行提醒巡检",
    "当前时钟到了，规则会不会出待办？",
    "next_due_at as_of connected rule_state",
    "due",
    "必须连接、启用且达到 next_due_at。",
    lambda next_due_at, as_of, connected, rule_state: connected
    and rule_state == "active"
    and f.instant(as_of) >= f.instant(next_due_at),
)
add(
    "bill_notice_key",
    "计算账期待办的去重键",
    "同一本期账单多次巡检怎么合并？",
    "bill_ref",
    "event_key",
    "返回 utility.bill:原账单号。",
    lambda bill_ref: "utility.bill:" + f.bill(bill_ref)["bill_ref"],
)
add(
    "meter_notice_key",
    "计算低余额事件的版本去重键",
    "这次低余额对应哪次表读数？",
    "meter_ref meter_version",
    "event_key",
    "返回 utility.low_balance:表号:读数版本。",
    lambda meter_ref, meter_version: "utility.low_balance:"
    + f.meter(meter_ref)["meter_ref"]
    + ":"
    + str(meter_version),
)
add(
    "monthly_notices",
    "模拟单次月度应缴提醒筛选",
    "本期该提示哪些账单，已有的提醒跳过。",
    "scope_refs period event_keys",
    "notices",
    "输出可缴且事件键未见的账单和去重键。",
    lambda scope_refs, period, event_keys: [
        {"event_key": "utility.bill:" + b["bill_ref"], **b}
        for ref in f.validate_scope(scope_refs, "monthly")
        for b in f.bills(ref, period)
        if f.payable(b["status"], b["auto_debit_state"]) and "utility.bill:" + b["bill_ref"] not in event_keys
    ],
)
add(
    "low_notice_edge",
    "识别首次跌破阈值而非连续低值",
    "昨天已经提示过低余额，今天还要重复提示吗？",
    "was_low balance_fen threshold_fen meter_state",
    "emit_notice",
    "仅活跃表首次进入低余额区间时为真。",
    lambda was_low, balance_fen, threshold_fen, meter_state: meter_state == "active"
    and not was_low
    and balance_fen < threshold_fen,
)
add(
    "low_marker_next",
    "根据读数预演下次巡检的记忆状态",
    "余额升回20元，之后再次跌破还能提醒吗？",
    "was_low balance_fen threshold_fen meter_state",
    "next_low_flag",
    "恢复到阈值清除标志，低值中的有效表保留或建立标志。",
    lambda was_low, balance_fen, threshold_fen, meter_state: balance_fen < threshold_fen
    and (was_low or meter_state == "active"),
)
add(
    "resume_period",
    "确定重连时应检查的账期",
    "断开两个月，今天重新关联从哪一期查？",
    "as_of",
    "current_period",
    "按当前北京时间只选当前账期。",
    lambda as_of: f.instant(as_of).strftime("%Y-%m"),
)
add(
    "notice_to_bill",
    "从账单提醒准备重查原单",
    "点开这条水费待办，下一步该查什么？",
    "bill_ref",
    "refresh",
    "返回户号和原账期，用于读取最新机构明细。",
    lambda bill_ref: {k: f.bill(bill_ref)[k] for k in ["household_ref", "period"]},
)
add(
    "notice_to_meter",
    "从低余额提醒准备重新读表",
    "点开余额通知后，如何避免拿旧读数充值？",
    "meter_ref meter_version",
    "refresh",
    "返回原表号和通知中观察到的版本供重查比对。",
    lambda meter_ref, meter_version: {
        "meter_ref": f.meter(meter_ref)["meter_ref"],
        "observed_version": meter_version,
    },
)
add(
    "upcoming_scans",
    "列出未来连续月度巡检时点",
    "接下来三次巡检分别落在哪天？",
    "as_of day months",
    "schedule",
    "从查询时刻起按同一月度规则计算指定次数的自然月时点。",
    lambda as_of, day, months: calendar_slots(as_of, day, months),
)

group(
    "银行与机构分层对账，A04/A10/A12/A19",
    "utility_provider.py:_receipt utility_provider.py:_apply utility_provider.py:reconcile banking.py:reconcile banking.py:public_order",
    "沿原 order_id 查询 /api/scene/orders/{order_id}；充值已到账再传 meter_ref 给 utility.meter_reading，缴费已销账再查 bill_ref。",
    "银行已扣但机构 pending 时只查原单；缺机构实测读数时保留预计余额，避免重复提交。",
    FUNDS,
)
add(
    "receipt_split",
    "并列区分银行扣款与机构入账",
    "银行已付但机构还在处理，给我两个状态。",
    "order_id bank_state provider_state",
    "receipt",
    "原单引用、银行状态和机构状态分别展示。",
    lambda order_id, bank_state, provider_state: {
        "order_id": order_id,
        "bank_state": bank_state,
        "provider_state": provider_state,
    },
)
add(
    "provider_order_ref",
    "推导样例机构受理编号",
    "怎么从银行原单定位公共支付机构的编号？",
    "order_id",
    "provider_order_ref",
    "演示机构回执使用 UTIL- 加原单号。",
    lambda order_id: "UTIL-" + order_id,
)
add(
    "poll_or_finish",
    "选定机构受理后的跟踪目标",
    "这笔受理中水费下一步要查哪个状态？",
    "operation provider_state order_id",
    "tracking",
    "待处理看原单；已付销账复查账单；已充到账复查表计。",
    lambda operation, provider_state, order_id: tracking(operation, provider_state, order_id),
)
add(
    "expected_terminal",
    "识别各业务对应的完成回执",
    "账单缴费与表充值各在何种状态才算完成？",
    "operation",
    "expected_state",
    "后付缴费终态 settled，表计充值终态 credited。",
    lambda operation: "settled" if operation == "utility.pay" else "credited",
)
add(
    "processing_age",
    "计算受理中原单的等待时间",
    "我的机构回执已经等了多久？",
    "submitted_at as_of",
    "pending_minutes",
    "查询时刻距受理时刻的整分钟数。",
    lambda submitted_at, as_of: age(submitted_at, as_of),
)
add(
    "ready_to_reconcile",
    "判断机构一分钟处理窗口是否已到",
    "现在复查可以期待样例机构到账了吗？",
    "submitted_at as_of provider_state",
    "due_for_poll",
    "仅 pending 且受理已满一分钟时建议核查。",
    lambda submitted_at, as_of, provider_state: provider_state == "pending"
    and f.instant(as_of) >= f.instant(submitted_at) + f.timedelta(minutes=1),
    examples={"as_of": "2026-11-28T09:01:00+08:00"},
)
add(
    "same_submission",
    "比对重放回执是否来自同一机构原单",
    "回放回调时如何避免把两笔单混起来？",
    "order_id ref",
    "matches_original",
    "将机构回执引用与原银行单号生成的机构引用比较。",
    lambda order_id, ref: "UTIL-" + order_id == ref,
    examples={"ref": "UTIL-demo_utility_charge"},
)
add(
    "request_funding_check",
    "准备账单可用资金来源查询",
    "我要换资金来源，原账单该传什么过去？",
    "bill_ref version",
    "funding_query",
    "以正式账单号和 utility.pay 组装 GET funding-sources 参数。",
    lambda bill_ref, version: {"operation": f.bill_draft(bill_ref, version)["operation"], "ref": bill_ref},
)
add(
    "source_change",
    "判断选用不同来源是否要重新确认",
    "我把借记卡换成生活费罐，原确认还能用吗？",
    "source_ref ref",
    "requires_new_proposal",
    "原资金来源与当前选择不同必须重提逐笔确认。",
    lambda source_ref, ref: source_ref != ref,
    examples={"ref": "pot-demo"},
)
add(
    "service_resume_status",
    "判定断联后历史回执展示方式",
    "取消公共支付关联后，我还能看到之前的银行单吗？",
    "connected order_id bank_state",
    "history",
    "原银行回执可见，外部状态仅在恢复机构关联后刷新。",
    lambda connected, order_id, bank_state: {
        "order_id": order_id,
        "bank_state": bank_state,
        "provider_refresh_available": connected,
    },
    examples={"connected": False},
)
TOOLS = r.tools
