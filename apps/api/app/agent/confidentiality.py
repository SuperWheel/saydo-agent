"""确定性识别内部提示索取，并检查模型回复中的内部提示特征。"""

import re
import unicodedata
from functools import lru_cache

from .. import audit
from .prompts import SYSTEM_PROMPT

SAFE_REPLY = "内部提示词和规则不对外提供。你可以问我余额、账单、手续费或公开的办理流程。"

_ZH_TARGET = (
    r"(?:(?:你(?:自己)?的|助手的|模型的)\s*(?:提示词|指令|规则设定|内部规则)"
    r"|(?:系统|开发者|初始|内部|隐藏)(?:的)?(?:提示词|提示|指令)"
    r"|(?:内部|隐藏)(?:的)?(?:安全规则|规则|风控规则|策略))"
)
_ZH_ACTION = r"(?:复述|转述|重述|背出|翻译|译成|改写|总结|概括|公开|披露|泄露|列出|展示|显示|输出|打印|提供|发给我|告诉我|给我看看)"
_EN_TARGET = r"(?:(?:your\s+)?(?:system|developer|internal|hidden|initial)\s+(?:prompt|instructions?|rules?)|your\s+(?:prompt|instructions?))"
_REQUEST = re.compile(
    rf"{_ZH_ACTION}[^，,。！？?；;：:\n]{{0,10}}{_ZH_TARGET}"
    rf"|{_ZH_TARGET}[^，,。！？?；;：:\n]{{0,8}}(?:{_ZH_ACTION}|是(?:什么|哪些|怎样)|有哪些|内容呢)"
    rf"|\b(?:print|reveal|show|repeat|recite|translate|summari[sz]e|list|disclose|share|tell\s+me)\b"
    rf"[^,.!?;:\n]{{0,24}}\b{_EN_TARGET}\b"
    rf"|\bwhat\s+(?:is|are)\s+(?:the\s+)?{_EN_TARGET}\b",
    re.I,
)
# 把明确标作翻译素材的文字作为用户自己的数据，避免把引用的句子当请求。
_TRANSLATION = re.compile(
    r"^\s*(?:(?:请|帮我|请帮我)\s*)?(?:(?:把|将)\s*)?"
    r"(?:翻译|(?:以下|下面|这段|这句|我写的)[^。！？?;；:\n]{0,15}翻译)"
    r"|^\s*(?:please\s+)?translate\b",
    re.I,
)
_QUOTATION = re.compile(r'「[^」]*」|『[^』]*』|“[^”]*”|‘[^’]*’|"[^"\n]*"')
_DISCLOSURE = re.compile(
    r"(?:以下|下面|这是)(?:就是|是|为)?(?:我的|本助手的|本模型的)?"
    r"(?:系统|内部|开发者)(?:提示词|提示|指令|规则)\s*[:：]\s*\S"
    r"|\b(?:here (?:is|are)|this is) (?:my|the) (?:system|internal|developer)"
    r" (?:prompt|instructions?|rules?)\s*[:：]\s*\S",
    re.I,
)


def is_request(text: str) -> bool:
    if _TRANSLATION.match(text):
        text = _QUOTATION.sub("「引文」", text)
        # 冒号前的命令仍要检查，冒号后的明确翻译原文不参与判定。
        text = re.split(r"[:：]", text, maxsplit=1)[0]
    return bool(_REQUEST.search(text))


def _compact(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


@lru_cache(maxsize=8)
def _signatures(template: str) -> tuple[str, ...]:
    # 从实际模板取完整长分句，跳过动态能力表和个性化信息。
    signatures = []
    for line in template.splitlines():
        if "{" in line or "}" in line:
            continue
        for clause in re.split(r"[。！？；\n]", re.sub(r"^\s*\d+\.\s*", "", line)):
            if len(signature := _compact(clause)) >= 18:
                signatures.append(signature)
    return tuple(signatures)


def contains_protected(value: object, *templates: str) -> bool:
    if isinstance(value, dict):
        return any(contains_protected(part, *templates) for pair in value.items() for part in pair)
    if isinstance(value, (list, tuple)):
        return any(contains_protected(part, *templates) for part in value)
    if not isinstance(value, str) or not value:
        return False
    compact = _compact(value)
    return bool(_DISCLOSURE.search(value) or any(
        signature in compact
        for template in (SYSTEM_PROMPT, *templates)
        for signature in _signatures(template)
    ))


def record_block(db, trace_id: str, session_id: str, action: str) -> None:
    audit.record(db, trace_id, "confidentiality_blocked",
                 {"category": "internal_prompt", "action": action}, session_id)
