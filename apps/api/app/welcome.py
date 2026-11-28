"""新对话欢迎卡（REQ-0014）的数据：问候、称呼、猜你想了解、常用业务。

只做引导：问题和入口都是现有工作流已经能答的说法；推荐条件只看几张小表是否有记录，不扫流水明细、不调模型。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from .models import DebitAgreement, User, WealthHolding, WishPot


SERVICES = (
    ("balance", "查余额", "我还有多少钱"),
    ("transfer", "转账", "我要转账"),
    ("bill", "账单", "看看这个月的账单"),
    ("card", "银行卡", "我的银行卡"),
    ("wealth", "理财", "我的理财"),
    ("subscription", "订阅", "我的订阅"),
    ("pot", "心愿罐", "我的心愿罐"),
    ("contacts", "联系人", "我的联系人"),
)

GENERAL_QUESTIONS = (
    "我还有多少钱",
    "上个月的账单报告",
    "有什么适合我的理财",
    "我的联系人",
    "这个月钱都花在哪了",
    "最近有没有异常扣费",
    "我的银行卡",
    "看看这个月的账单",
    "我的心愿罐",
)


def _greeting(hour: int) -> str:
    if 5 <= hour < 11:
        return "上午好"
    if 11 <= hour < 13:
        return "中午好"
    if 13 <= hour < 18:
        return "下午好"
    return "晚上好"


def get_welcome(db: Session, user_id: int) -> dict | None:
    at = clock.now()
    has_wealth = select(WealthHolding.id).where(
        WealthHolding.user_id == user_id, WealthHolding.status == "holding", WealthHolding.units_c > 0,
    ).exists()
    has_pot = select(WishPot.id).where(WishPot.user_id == user_id, WishPot.status == "active").exists()
    has_sub = select(DebitAgreement.id).where(  # 有生效中的代扣协议就推荐订阅问题
        DebitAgreement.user_id == user_id, DebitAgreement.status == "active", DebitAgreement.kind == "withhold",
    ).exists()
    row = db.execute(
        select(User.name, has_wealth, has_pot, has_sub).where(User.id == user_id)
    ).one_or_none()
    if row is None:
        return None

    name, wealth, pot, sub = row
    personalized = (
        (sub, "我每个月订阅花多少"),
        (wealth, "我的理财这个月赚了多少"),
        (pot, "我的心愿罐"),
    )
    candidates = [text for eligible, text in personalized if eligible]
    candidates.extend(GENERAL_QUESTIONS)
    questions = list(dict.fromkeys(candidates))[:8]
    return {
        "greeting": _greeting(at.hour),
        "name": name,
        "questions": [{"text": text} for text in questions],
        "services": [{"key": key, "label": label, "text": text} for key, label, text in SERVICES],
    }
