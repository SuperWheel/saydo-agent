"""识别密码办理或主动交付凭据，不把原文交给模型、工具、历史记录或渠道转交。"""

import re
import unicodedata

GUIDE = ("银行卡或支付密码的修改、重置，请本人通过发卡银行官方 App 的安全中心或银行网点办理。"
         "本演示仅提供渠道指引。交易核身请使用银行页面的安全输入框，请勿在聊天中发送密码或短信验证码。")

_PASSWORD = r"(?:(?:银行卡|借记卡|信用卡|支付|交易|取款|卡)(?:的)?)?(?:密码|PIN码?)"
_CHANGE = r"(?:修改|更改|重设|重置|更换|设置|找回|忘记|忘了|改|换)"
_OPERATION = re.compile(
    rf"{_CHANGE}(?:下|一下|了|我的|本人的|我这张|这张|一张|个)*{_PASSWORD}"
    rf"|{_PASSWORD}(?:要|想|可以|应该|能|怎么|如何|在哪里|在哪儿|在哪|需要|我要|我想|我)?{_CHANGE}", re.I)
_DISCLOSURE = re.compile(
    rf"(?:{_PASSWORD}|(?:短信)?验证码|动态口令)(?:是|为|等于|[:=]|发给你|告诉你|改成|改为|设为|设置为)*"
    r"[“\"']?(?:[0-9][0-9\s-]{3,}|[A-Za-z][A-Za-z0-9@!#$%_-]{3,})", re.I)
_SPOKEN_CODE = re.compile(r"(?:密码|验证码|动态口令)(?:是|为|[:=])[零一二三四五六七八九两]{4,}")
_GENERAL = re.compile(r"(?:手续费|收费|免费|费用|多少钱|区别|为什么|是什么意思|翻译|译成|译为)")


def is_code_reply(text: str) -> bool:
    return bool(re.fullmatch(r"(?:是|是这个)?\s*[0-9０-９零一二三四五六七八九两]{4,8}\s*[。.]?", text.strip()))


def needs_secure_channel(text: str) -> bool:
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    if _DISCLOSURE.search(compact) or _SPOKEN_CODE.search(compact):
        return True
    return any(_OPERATION.search(clause) and not _GENERAL.search(clause)
               for clause in re.split(r"[，,。；;!?！？\n]|然后|顺便", compact))
