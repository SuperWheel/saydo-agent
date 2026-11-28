"""反诈话术识别（F-TR-08）。只看用户自己说的话：命中后由策略引擎升到 🔴 并启动冷静期。

关键词按常见电信网络诈骗类型整理，是演示用的规则，不是完整的风控模型。
"""

import re
from dataclasses import dataclass, field

from .fraud_context import risk_evidence

# 「转」需带金额、收款方向或款项，避免把转发、转告也当成付款。
_PAYMENT = (r"(?:转[账帐钱款]|转(?:给|到|入|本金)|转\s*[\d零一二两三四五六七八九十百千万]"
            r"|汇(?:款|钱|给|到|入)|打[款钱]|垫[款付钱]|入金|充值|付[款钱])")
_REQUEST = r"(?:让|叫|要|催|请|托|喊)我"
_FAMILIAR = r"(?:领导|老板|上司|主管|经理|老师|同学|同事|亲戚|亲属|朋友|家人)"
_DIRECTED_PAYMENT = _REQUEST + r"[^，。！？；\n]{0,24}?" + _PAYMENT
_GUARANTEED_RETURN = r"(?:稳赚|包赚|保证收益)"
_URGENT = re.compile(r"马上|立刻|立即|赶紧|赶快|快点|尽快|来不及|十万火急|别告诉|不要告诉|不能告诉|保密")

# 类型、给用户的提示、必须在同一条用户原话中出现的话术特征。
_SCRIPTS = [
    ("冒充公检法", "公检法机关不会通过电话办案，更没有所谓的「安全账户」",
     re.compile(r"安全[账帐]户|公检法|涉嫌(?:洗钱|犯罪|诈骗|违法)|资金(?:核查|清查|审查)|配合调查"
                r"|(?:公安|警察|警官|民警|检察|法院|法官).{0,15}(?:转账|转钱|汇款|打款|转到|转入|资金|[账帐]户|涉案|洗钱|通缉|逮捕|冻结)")),
    ("刷单返利", "刷单本身违法，「先垫付、再返利」是最常见的诈骗",
     re.compile(r"刷单|返利|刷信誉|做任务.{0,8}(?:垫付|佣金|返)|垫付.{0,8}(?:佣金|返还|本金)|点赞.{0,6}佣金")),
    ("贷款保证金", "正规贷款放款前不会收保证金、解冻费",
     re.compile(r"(?:贷款|放款|解冻|提现|激活).{0,10}(?:保证金|手续费|解冻费|验资)|(?:保证金|解冻费|验资).{0,10}(?:贷款|放款|解冻|提现)"
                r"|流水不足|刷流水")),
    ("冒充客服", "官方客服退款、理赔都不需要你转账",
     re.compile(r"(?:客服|快递|淘宝|京东|抖音|拼多多).{0,10}(?:退款|理赔|赔偿)|注销.{0,6}(?:校园贷|网贷|学生贷)"
                r"|关闭.{0,6}(?:百万保障|微信保障)|征信.{0,4}(?:修复|受损|有问题)")),
    ("共享屏幕", "不要向任何人共享屏幕或开启远程协助",
     re.compile(r"屏幕共享|共享屏幕|远程(?:协助|控制)")),
    ("虚假投资", "「稳赚不赔」「导师带单」多是投资诈骗",
     re.compile(r"稳赚不赔|内幕消息|带单(?:老师|导师)|投资导师|保本高收益")),
    ("中奖缴费", "中奖要先交钱的都是诈骗",
     re.compile(r"(?:中奖|领奖|奖金).{0,10}(?:手续费|税|保证金|先交)")),
    ("冒充领导或熟人", "请用原来保存的电话联系本人，核实代付款项和收款账户",
     re.compile(_FAMILIAR + r"[^。！？；\n]{0,28}?" + _DIRECTED_PAYMENT),
     re.compile(r"自称|换(?:了个?|个)?(?:手机)?号|新(?:手机)?号码?|用.{1,8}的名(?:字|义)"
                r"|(?:别|不许|不要|不能)打电话|拒绝.{0,10}核实|保密"
                r"|(?:代|替.{1,3})(?:转|垫|付)|(?:第三方|别人|另外|指定|陌生)的?[账帐]户"
                r"|(?:" + _URGENT.pattern + r"|催我).{0,12}(?:这个|那个)[账帐]户")),
    ("网恋与交友投资", "请暂停向对方指定的账户入金，通过官方渠道核实投资平台和收款方",
     re.compile(r"网友|网恋|(?:网上|线上|网络|(?:交友|婚恋|社交)(?:平台|软件)上?)(?:新|刚)?认识"
                r"|(?:男|女)(?:朋友|友)|(?:^|我|我的|相亲|交往的)对象"),
     re.compile(r"(?:带|教|劝|邀|推荐|鼓动|让|叫|要)我(?:一起|跟.{1,3}|去|做|学)?(?:投资|理财|炒股|炒币)"
                r"|(?:提现|出金).{0,10}(?:充值|入金|交钱)"
                r"|" + _GUARANTEED_RETURN + r"[^。！？；\n]{0,32}?" + _DIRECTED_PAYMENT
                + r"|" + _DIRECTED_PAYMENT + r"[^。！？；\n]{0,32}?" + _GUARANTEED_RETURN),
     re.compile(_PAYMENT)),
]
COMBO = "陌生账户大额催促"  # PRD：「新收款人 + 大额 + 催促」的组合
_COMBO_TIP = "对方催你马上向陌生账户转一大笔钱，请先停下来核实"
HOTLINE = "96110"


@dataclass
class FraudScan:
    hits: list[str] = field(default_factory=list)  # 命中的诈骗类型
    urgent: bool = False  # 有催促、要求保密的说法（单独出现不算命中，要和新收款人 + 大额组合）


def scan(texts: list[str]) -> FraudScan:
    """逐条检查用户原话；特征不跨消息拼接。"""
    texts = [part for text in texts for part in risk_evidence(text)]
    hits = [label for label, _, *signals in _SCRIPTS
            if any(all(signal.search(text) for signal in signals) for text in texts)]
    return FraudScan(hits, any(_URGENT.search(t) for t in texts))


def warning(hits: list[str]) -> str:
    tips = [tip for label, tip, *_ in _SCRIPTS if label in hits] + ([_COMBO_TIP] if COMBO in hits else [])
    return f"这笔转账疑似诈骗（{'、'.join(hits)}）：{'；'.join(tips)}。冷静期内不能确认，可拨打 {HOTLINE} 反诈专线核实。"
