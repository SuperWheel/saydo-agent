"""识别购物计划授权范围的咨询，并将口语问题映射到公开条目。"""

import re


_SHOPPING_PLAN = re.compile(r"购物|采购|代购|订购|商家|商户|店家|订单|下单|订花|买花")
_PLAN = re.compile(r"计划|定时|预约|到期|届时|原授权|签约")
_PRICE = re.compile(r"预算|上限|限价|报价|涨价|超支|差价")
_RECIPIENT = re.compile(r"收货[人方]|收货对象|收件[人方]|收礼人|收礼对象|配送对象|送货对象|签收人")
_QUESTION = re.compile(r"能否|是否|能不能|会不会|可不可以|要不要|需不需要|(?:怎么|如何)(?:办|处理)"
                       r"|什么条件|什么规则|有何影响|[吗么][？?。！!\s]*$")
_EFFECT = re.compile(r"付款|扣款|支付|(?:直接|自动|继续|按时|还能)[付扣]|下单|执行|授权|签约|重签|重新确认|规则|怎么办|如何处理")
# 陈述商家改了收货人或举例说明金额，不等同于本轮请助手改订单、下单或查询本人记录。
_SERVICE = re.compile(r"(?:帮我|替我|给我|麻烦|请(?!问)|我要|我想)(?:把|将|先|再|直接|现在|立即)?"
                      r"(?:查|看|调|换|改|订|买|下单|付|扣|转|取消|停|签|办理)"
                      r"|(?:能否|能不能|可否|可不可以)(?:帮我)?(?:查|查看|查询|核对一下|核实一下)(?:我的|这笔|一下|查)"
                      r"|(?:^|[，,。；;！？!?]|顺便|另外|然后|同时)\s*(?:请|帮我|替我)?(?:把|将).{0,20}(?:改成|改为|换成|调到|提高到)"
                      r"|(?:^|[，,。；;！？!?]|顺便|另外|然后|同时)\s*(?:查|看看|取消|撤销|停掉|下单|创建|签署|立即支付)"
                      r"|订单号|扣(?:过|了|成功)|付(?:过|了|成功)|有没有扣|订单状态|执行进度")
_CLAUSES = re.compile(r"[，,。；;！？!?\n]|顺便|另外|然后|同时")
_FOLLOWUP = re.compile(r"(?:这样|那|那样)?(?:还|就)?(?:可以吗|行吗|怎么办|如何处理)")


def plan_scope_query(text: str) -> str | None:
    if not (_PLAN.search(text) and _QUESTION.search(text) and _EFFECT.search(text)):
        return None
    if not (_SHOPPING_PLAN.search(text) or _RECIPIENT.search(text)) or _SERVICE.search(text):
        return None
    # 另一分句还问了独立业务时，让正常的多意图分流处理。
    topics = (_SHOPPING_PLAN, _PLAN, _PRICE, _RECIPIENT, _EFFECT)
    for part in _CLAUSES.split(text):
        part = part.strip()
        if part and not _FOLLOWUP.fullmatch(part) and not any(topic.search(part) for topic in topics):
            return None
    if _RECIPIENT.search(text):
        return "定时购物计划变更收货对象后，原授权能否继续到期扣款"
    if _PRICE.search(text):
        return "定时购物计划的商户报价、签约预算上限与到期付款授权规则"
    return None
