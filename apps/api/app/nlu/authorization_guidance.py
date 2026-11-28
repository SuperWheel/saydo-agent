"""识别用户询问个人授权的效力。实际查账、申购和授权管理继续走业务流程。"""
import re


_ASK_EFFECT = re.compile(r"能否|是否|是不是|算不算|算是|等于|意味着|还会|会不会|能不能|还[能可]|可不可以|何种影响|什么影响|[吗么][？?。！!\s]*$")
_FAVORITE = re.compile(r"收藏|关注|自选")
_INVESTMENT = re.compile(r"理财|基金|银行|投资|申购|买入")
_BUY_AUTH = re.compile(r"(?:自动|代为|替我|允许|同意|授权).{0,10}(?:买|申购|扣款)|(?:交易|购买|买入|申购|扣款).{0,6}(?:授权|同意)")
_FAMILY = re.compile(r"亲情|亲密支付|亲属.{0,4}授权|家人.{0,4}授权|免密")
_MERCHANT = re.compile(r"商家|商户|订阅|续费|会员|购物网站")
_CHANGE = re.compile(r"更换|换(?:了|成|过|卡)|变更|改(?:了|成|过|为)")
_OLD_CONFIRM = re.compile(r"确认卡|待确认|旧单|原单|原交易")
_REVOKED = re.compile(r"(?:已(?:经)?|刚刚?|如果|假如)(?:我|把.{0,10})?(?:撤销|撤回|取消|停用|关闭|解除)"
                      r"|(?:撤销|撤回|取消|停用|关闭|解除)(?:了|.{0,10}(?:后|以后|之后))")
_FAMILY_SCOPE = re.compile(r"额度|豁免|免验证|(?:继续|还能|依然|仍然).{0,4}免密")
# 只处理授权的效力；同一轮另外要求查询、修改、付款或购买时，交回业务分流。
_SERVICE = re.compile(
    r"(?:^|[，,。；;！？!?]|顺便|另外|然后|同时|能不能|能否|可以|麻烦|再)\s*(?:(?:请|麻烦)?(?:帮我|替我|给我)|请(?!问)|我要|我想)(?:先|再|现在|直接)?(?:把|将|查|看|调|改|换|开通|撤销|关闭|取消|买|申购|转账|付)"
    r"|(?:^|[，,。；;！？!?]|顺便|另外|然后|再)\s*(?:查一下|查查|查看|查询|列出|看看|打开|办理|购买|申购|转给|给.{1,6}转)"
    r"|(?:还剩|剩余).{0,5}(?:多少|几)|(?:授权|额度).{0,4}(?:到期日|剩多少|怎么改)|(?:授权|免密).{0,4}(?:开着|开通了|关了吗|撤销了吗)")


def authorization_effect_query(text: str) -> str | None:
    if not _ASK_EFFECT.search(text) or _SERVICE.search(text):
        return None
    if _FAVORITE.search(text) and _INVESTMENT.search(text) and _BUY_AUTH.search(text):
        return "收藏理财产品是否授权银行自动申购"
    if _FAMILY.search(text) and not _MERCHANT.search(text):
        if _REVOKED.search(text) and _FAMILY_SCOPE.search(text):
            return "撤销亲情支付授权后原额度是否仍有效"
        if "卡" in text and _CHANGE.search(text) and _OLD_CONFIRM.search(text):
            return "更换亲情授权付款卡后旧确认卡是否仍有效"
    return None
