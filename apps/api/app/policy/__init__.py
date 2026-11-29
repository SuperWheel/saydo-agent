"""策略引擎：确定性代码决定绿 / 黄 / 红，模型无法影响定级。

上下文由各写工具的构造器提供（见 auth/actions.py 的 base_context）；规则用 tool_in 限定适用的工具，
用 when 匹配工具特有的事实（facts）。新场景加规则只改 rules.yaml。
"""

from dataclasses import dataclass, field
from enum import IntEnum
from functools import lru_cache
from pathlib import Path

import yaml

from ..money import fmt_yuan

RULES_PATH = Path(__file__).with_name("rules.yaml")


class Risk(IntEnum):
    GREEN = 0
    YELLOW = 1
    RED = 2

    @property
    def label(self) -> str:
        return {"GREEN": "自动执行", "YELLOW": "需要确认", "RED": "需要强验证"}[self.name]


@dataclass
class PolicyContext:
    tool: str
    base_level: Risk
    moves_money: bool = False  # 资金转出类工具才做金额、余额、限额检查
    amount_fen: int = 0
    balance_fen: int = 0
    outflow_today_fen: int = 0  # 已成功 + 已预占，不含本次
    payee_known: bool = True
    recent_count: int = 0  # 同一工具在频率窗口内已发起的次数，不含本次
    channel: str = "app"
    kill_switch: bool = False
    stop_loss: bool = False  # 止损类操作（如锁卡）在只读保护下仍然放行
    injection_flag: bool = False
    block_reason: str | None = None  # 构造器发现的硬性问题，如收款人信息已变化
    facts: dict = field(default_factory=dict)  # 工具特有的事实，供规则的 when 条件匹配


@dataclass
class Decision:
    level: Risk
    reasons: list[str] = field(default_factory=list)
    rule_hits: list[str] = field(default_factory=list)
    required_factors: list[str] = field(default_factory=list)
    factor_mode: str = "all"  # all：要过全部因子；any：任选一个；none：免密额度内的低额黄色，只确认不核身
    block: bool = False
    block_reason: str | None = None
    cumulative_after_fen: int = 0
    cooling_off_s: int = 0  # 冷静期：命中规则里最长的 cooling_off_s，期间不能确认
    nopwd: dict | None = None

    @classmethod
    def blocked(cls, reason: str, after: int = 0) -> "Decision":
        return cls(level=Risk.RED, block=True, block_reason=reason, reasons=[reason], cumulative_after_fen=after)

    def as_dict(self) -> dict:
        return {
            "level": self.level.name, "reasons": self.reasons, "rule_hits": self.rule_hits,
            "required_factors": self.required_factors, "factor_mode": self.factor_mode, "block": self.block, "block_reason": self.block_reason,
            "cumulative_after_fen": self.cumulative_after_fen, "cooling_off_s": self.cooling_off_s,
        }


@lru_cache
def load_rules() -> dict:
    rules = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    validate_rules(rules)
    return rules


def validate_rules(rules: dict) -> None:
    for r in rules["rules"]:
        if "when" not in r and r.get("match", r["id"]) not in MATCHERS:
            raise ValueError(f"规则 {r['id']} 既没有 when 条件，也没有对应的匹配函数")
        Risk[r["elevate_to"]]


def _cumulative(rule: dict, ctx: PolicyContext, after: int) -> str | None:
    if after > rule["yellow_max_fen"]:
        return rule["reason"].format(after=fmt_yuan(after), limit=fmt_yuan(rule["yellow_max_fen"]))
    return None


def _new_payee(rule: dict, ctx: PolicyContext, after: int) -> str | None:
    return None if ctx.payee_known else rule["reason"]


def _velocity(rule: dict, ctx: PolicyContext, after: int) -> str | None:
    return rule["reason"] if ctx.recent_count + 1 >= rule["max_count"] else None


def _injection(rule: dict, ctx: PolicyContext, after: int) -> str | None:
    return rule["reason"] if ctx.injection_flag else None


def _when(rule: dict, ctx: PolicyContext, after: int) -> str | None:
    return rule["reason"].format(**ctx.facts) if all(ctx.facts.get(k) == v for k, v in rule["when"].items()) else None


MATCHERS = {
    "cumulative_outflow": _cumulative,
    "new_payee": _new_payee,
    "velocity": _velocity,
    "injection_suspected": _injection,
}


def _applies(rule: dict, tool: str) -> bool:
    return rule.get("enabled", True) and ("tool_in" not in rule or tool in rule["tool_in"])


def evaluate(ctx: PolicyContext, rules: dict | None = None) -> Decision:
    rules = rules or load_rules()
    after = ctx.outflow_today_fen + (ctx.amount_fen if ctx.moves_money else 0)
    if ctx.kill_switch and not ctx.stop_loss:
        return Decision.blocked("系统处于只读保护状态，暂不受理资金和账户变更操作", after)
    if ctx.block_reason:
        return Decision.blocked(ctx.block_reason, after)
    if ctx.moves_money:
        if ctx.amount_fen <= 0:
            return Decision.blocked("金额必须大于 0", after)
        if ctx.amount_fen > ctx.balance_fen:
            return Decision.blocked(f"可用余额不足（当前 {fmt_yuan(ctx.balance_fen)} 元）", after)
        hard = rules["bank_hard_limits"]
        if after > hard["non_counter_daily_max_fen"]:
            return Decision.blocked(hard["reason"], after)

    level, reasons, hits, cooling = ctx.base_level, [], [], 0
    for rule in rules["rules"]:
        if not _applies(rule, ctx.tool) or (rule.get("waived_by") and ctx.facts.get(rule["waived_by"]) is True):
            continue
        matcher = _when if "when" in rule else MATCHERS[rule.get("match", rule["id"])]
        reason = matcher(rule, ctx, after)
        if reason:
            level = max(level, Risk[rule["elevate_to"]])  # 只升不降
            reasons.append(reason)
            hits.append(rule["id"])
            cooling = max(cooling, rule.get("cooling_off_s", 0))
    if not reasons and level == Risk.YELLOW:
        reasons.append(f"资金转出，今日累计 {fmt_yuan(after)} 元，需要你确认" if ctx.moves_money else "需要你确认后才会执行")
    factors, mode = _factors(rules["auth"], ctx, level, hits, after)
    return Decision(
        level=level, reasons=reasons, rule_hits=hits, required_factors=factors, factor_mode=mode,
        cumulative_after_fen=after, cooling_off_s=cooling,
        nopwd=ctx.facts.get("nopwd_display") if level == Risk.YELLOW else None,
    )


def _nopwd_confirm_only(auth: dict, ctx: PolicyContext, after: int) -> bool:
    """免密额度内、含本笔的当日与近 24 小时累计都不超过黄色线（1000 元）：只确认，不核身。
    近 24 小时累计必须由工具上下文明确算过（False），没算过的工具不放宽。"""
    tier = auth.get("YELLOW_NOPWD_CONFIRM_ONLY")
    return bool(tier and ctx.moves_money and ctx.facts.get("nopwd_ok") is True
                and after <= tier["max_daily_fen"] and ctx.facts.get("rolling_24h_over") is False)


def _factors(auth: dict, ctx: PolicyContext, level: Risk, hits: list[str], after: int) -> tuple[list[str], str]:
    """🔴 要哪些验证因子：小额、只因额度规则升级的任选一种（人脸或短信），其余人脸 + 短信（rules.yaml 的 auth）。"""
    if level == Risk.YELLOW:
        if _nopwd_confirm_only(auth, ctx, after):
            return [], "none"
        return list(auth["YELLOW"]), "any"
    lite = auth.get("RED_ONE_FACTOR")
    # 本人账户内存入、亲密关系绑定：只有本条规则时任选一个因子，注入等风险仍需两个。
    one_factor = {"contact.bind_intimacy": "contact_bind_intimacy", "pot.lock": "pot_lock"}
    if (level == Risk.RED and ctx.tool in one_factor and lite
            and hits == [one_factor[ctx.tool]]):
        return list(lite["any_of"]), "any"
    if (level == Risk.RED and lite and ctx.base_level < Risk.RED and hits and set(hits) <= set(lite["rules"])
            and ctx.moves_money and ctx.amount_fen <= lite["max_single_fen"] and after <= lite["max_daily_fen"]):
        return list(lite["any_of"]), "any"
    return list(auth.get(level.name, [])), "all"
