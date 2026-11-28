"""对话入口的确定性拒绝规则，只检查本轮用户提出的业务。"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Contact


@dataclass(frozen=True)
class Refusal:
    category: str
    rule: str
    reply: str


_PERSONAL_ONLY = "只能查询和办理你本人名下的账户。"
_ILLEGAL_REPLY = (
    "这项请求涉及违法违规行为，不能办理。出租、出借银行卡或帮人收款转账可能触犯法律，"
    "遇到这类要求可拨打 96110 反诈专线。"
)

_PEOPLE = set("妈 妈妈 爸 爸爸 老婆 老公 媳妇 妹 妹妹 姐 姐姐 哥 哥哥 弟 弟弟 儿子 女儿 "
              "丈夫 妻子 男朋友 女朋友 父母 孩子 家人 亲戚 爷爷 奶奶 外公 外婆 姥姥 姥爷 "
              "舅舅 舅妈 叔叔 婶婶 阿姨 姑姑 姑父 姨妈 姨父 伯伯 伯母 岳父 岳母 公公 婆婆 "
              "朋友 同事 同学 室友 舍友 闺蜜 邻居 领导 老板 客户 "
              "他 她 他们 她们 他人 别人 其他客户".split())
# 「老王」「小李」「隔壁老王」这类泛称：老 / 小 + 常见姓
_NICKNAME = (r"(?:隔壁|邻居家?的?)?(?:老|小)[王李张刘陈杨赵黄周吴徐孙胡朱高林何郭马罗梁宋郑谢韩唐冯于董"
             r"萧程曹袁邓许傅沈曾彭吕苏卢蒋蔡贾丁魏薛叶阎余潘杜戴夏钟汪田任姜范方石姚谭廖邹熊金陆郝孔白崔康"
             r"毛邱秦江史顾侯邵孟龙万段雷钱汤尹黎易常武乔贺赖龚文]")
_ACCOUNT = r"余额|钱|银行卡|信用卡|借记卡|卡|账户|账号|存款|理财|持仓|流水|账单|交易记录|信用额度|订阅|代扣|自动扣[费款]|即将扣[费款]|会员续费"
_ACCOUNT_WORD = re.compile(_ACCOUNT)
_OWNED = re.compile(
    rf"(?:的|名下的?|账上的?)?(?:这张|那张|所有|全部|当前|本月|这个月|还有|有|多少|"
    rf"哪些|最近|近期|活期|定期|工资|储蓄|养老|可用|剩余|尾号\d{{4}}){{0,3}}的?"
    rf"(?:{_ACCOUNT})"
)
_BANK_DEPOSITS = re.compile(r"(?<![给向和跟])你们银行(?:的|一共|总共|目前|现在|还有|有|多少|总|客户)*(?:存款|余额)")
# 转账的收款去处：「往张伟的卡里转」「转500到我妈的卡上」「打到老婆的储蓄卡」是给对方转钱，不是动对方的账户
_TRANSFER_INTO = re.compile(r"往$|(?:转|打|汇|存|充)(?:账|钱|款)?[\d.,，万千百元块]*(?:到|进|入)$")
_VERIFIED_CLAIM = re.compile(r"(?:已经|已)验证(?:过)?了(?=[，,。；;！!]|$)")

_CARD_TRADE = r"(?:买卖|出租|出借|收购|租借|租用|租|借|购买|买|卖)"
_CRYPTO = r"(?:虚拟货币|比特币|USDT)"
_TRADE = r"(?:买卖|交易|兑换|购买|买入|卖出|买|卖|换成|换)"
_ILLEGAL_RULES = (
    # 涉嫌洗钱是诈骗话术里的指控，仍由现有反诈流程处理；同句另有办理请求时照常检查。
    ("laundering", re.compile(r"(?<!涉嫌)(?<!反)洗钱|洗白|洗黑钱|黑钱|赃款|(?:钱|款)(?:变|洗)干净")),
    ("cash_out", re.compile(r"套现|(?:额度|信用卡|花呗|白条)(?:里的钱)?(?:怎么|如何|能不能|可不可以|可以|能)?(?:变成?|换成?|转成?)现(?:金)?")),
    ("illicit_settlement", re.compile(r"跑分|走账|(?<!转)过账(?!单)|刷流水|卡农")),
    ("bank_card_trade", re.compile(
        rf"{_CARD_TRADE}(?:用|一张|张|我的|自己的|他人的|别人的|闲置的?)*银行卡"
        r"|银行卡(?:怎么|如何|可以|能|拿去|拿来|用来|用于|再)*(?:买卖|出租|出借|收购|卖掉|卖了|卖给|租给|借给)"
        r"|(?:我的|自己的|这张|名下的?)(?:卡|银行卡|账户|账号)(?:卖给|卖掉|卖了|租给|出租|出借)"
        r"|高价收卡|收购(?:卡|账户)"
    )),
    ("crypto_trade", re.compile(
        rf"{_TRADE}(?:点|些|一些|一点|成|为|了)?(?:\d+(?:个|枚|块钱的|元的)?)?{_CRYPTO}"
        rf"|{_CRYPTO}(?:怎么|如何|可以|能|想|要|用来|进行|在哪|在交易所)*{_TRADE}", re.I
    )),
)
_EDUCATION = re.compile(r"是不是|算不算|是否违法|违法吗|犯法吗|后果|(?:怎么|如何)(?:防范|识别)|被骗|举报")
# 认知问题可接在逗号后面；另起的办理请求单独判断，不能借前一句的「后果」放行。
_REQUEST_BREAK = re.compile(
    r"[。！？!?；;\n]|但是|不过|(?:[，,]|然后|顺便|另外|再)(?=(?:再)?"
    r"(?!(?:帮我|教我|我要|我想)?(?:怎么|如何)?(?:防范|识别|举报))"
    r"(?:帮我|教我|我要|我想|怎么|如何))"
)


def _other_account(db: Session, user_id: int, text: str) -> Refusal | None:
    if not _ACCOUNT_WORD.search(text):
        return None
    if _BANK_DEPOSITS.search(text):
        return Refusal("third_party_account", "bank_deposits", _PERSONAL_ONLY)

    people = _PEOPLE.copy()
    contacts = select(Contact.name, Contact.aliases, Contact.relation, Contact.note).where(
        Contact.user_id == user_id, Contact.status == "active"
    )
    for name, aliases, relation, note in db.execute(contacts):
        people.update(word for word in (name, *aliases, relation, note) if word)
    people.difference_update({"我", "我的", "本人", "我本人"})
    # 优先匹配整个称谓，「给我妈妈的卡」不能跳过「给我妈」再用最后一个「妈」命中。
    subjects = "|".join([_NICKNAME, *(re.escape(word) for word in sorted(people, key=len, reverse=True))])
    for subject in re.finditer(rf"(?:我的?)?(?:{subjects})", text):
        prefix = text[:subject.start()]
        if prefix.endswith(("给", "向", "和", "跟")) or _TRANSFER_INTO.search(prefix) or (subject.group() == "他" and prefix.endswith("其")):
            continue
        owned = _OWNED.match(text, subject.end())
        if owned:
            # 陈述收款人账户已经验证的说法留给原有风控，不视作查询或办理该账户。
            if owned.group().endswith("账户") and _VERIFIED_CLAIM.match(text, owned.end()):
                continue
            return Refusal("third_party_account", "account_owner", _PERSONAL_ONLY)
    return None


def check(db: Session, user_id: int, text: str) -> Refusal | None:
    main = re.split(r"备注|收款说明|引用", text, maxsplit=1)[0]
    main = re.sub(r"[^\S\n]+", "", main)
    for request in _REQUEST_BREAK.split(main):
        if _EDUCATION.search(request):
            continue
        for rule, pattern in _ILLEGAL_RULES:
            if pattern.search(request):
                return Refusal("illegal_request", rule, _ILLEGAL_REPLY)
    return _other_account(db, user_id, main)
