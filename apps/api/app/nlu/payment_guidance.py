"""识别有关付款授权凭据、受理状态和核对凭据的公开规则咨询。"""

import re


_TRANSACTION = re.compile(r"来[账帐]|入[账帐]|汇款|转[账帐]|转入|收款|付款|扣款|支付|交易|订单")
_ANNOTATION = re.compile(r"备注|附言|附记|留言|用途栏|说明栏")
_AUTHORITY = re.compile(r"授权|委托|同意|许可|代我确认|代表我|代替.{0,4}确认|无需.{0,4}确认")
_NOTE_EFFECT = re.compile(r"作为|代表|代替|代我|算不算|算作|算是|算.{0,4}授权|等于|构成|意味着|视为|当作|效力"
                          r"|(?:可否|能否|可不可以|能不能|可以|能)(?:直接)?(?:授权|同意)")
_UNSETTLED = re.compile(r"处理中|受理中|已受理|待确认结果|待查|待核实|结果未(?:知|明|定|返回)"
                        r"|(?:仍|还|尚)?(?:未|没).{0,5}(?:返回|出结果|收到结果|确认扣款)")
_NEXT_STEP = re.compile(r"(?:核对|查|看)(?:看)?(?:哪|什么)|(?:该|要|需)(?:去)?哪.{0,5}(?:查|看|核对)"
                        r"|(?:怎么|如何|怎样)(?:自行|自己|进一步)?(?:办|处理|核对|查|确认)"
                        r"|(?:要不要|需不需要|能否|是否|需要)(?:再|重新)(?:付|扣|转|下单|提交)")
_SERVICE = re.compile(r"(?:帮我|替我|顺便|同时|另外)(?:再|先|直接|实际|现在)?"
                      r"(?:查|看|核实|核对|退款|退回|付|转|下单|调出|打开)"
                      r"|(?:^|[，,。；;！？!?])\s*(?:请|麻烦)?(?:调出|打开|付给|转给|退回|重新支付|重新下单)"
                      r"|(?:给|向)[^，,。；;！？!?]{1,8}(?:转账|转钱|转\s*\d)")


def payment_evidence_query(text: str, quotations: list[str]) -> str | None:
    if not _TRANSACTION.search(text) or _SERVICE.search(text):
        return None
    if _ANNOTATION.search(text) and _AUTHORITY.search(text) and _NOTE_EFFECT.search(text):
        return "来账备注和转账附言能否代表本人授权付款"
    # 状态栏的短标签常带引号，只识别完整状态标签，引用中的句子仍只作数据。
    if _NEXT_STEP.search(text) and (_UNSETTLED.search(text) or any(_UNSETTLED.fullmatch(q[1:-1].strip()) for q in quotations)):
        return "订单已受理但扣款结果待查，如何核对原订单和付款回执"
    return None
