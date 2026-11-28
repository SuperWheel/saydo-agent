"""微信公众号服务器回调与被动回复协议。

服务器验证和明文回调对令牌、时间戳和随机串签名。安全模式还将外层 XML 的 Encrypt
字段纳入签名，验签后才解密内层 XML。两层 XML 均禁止 DTD 和实体声明。
加密时依次封装 16 字节随机串、4 字节大端消息长度、消息正文和公众号 AppID，
按 32 字节补位后使用 AES-256-CBC 加密。被动回复先构造内层 XML，安全模式再加密签名。
"""

import base64
import hashlib
import hmac
import re
import secrets
import time
from xml.etree.ElementTree import ParseError

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException


class WxError(Exception):
    """微信回调或回复不符合协议。"""


def sign(token: str, timestamp: str, nonce: str, *extra: str) -> str:
    data = "".join(sorted((token, timestamp, nonce, *extra)))
    return hashlib.sha1(data.encode("utf-8")).hexdigest()


def _timestamp_value(timestamp: str) -> int:
    if not isinstance(timestamp, str) or not re.fullmatch(r"[+-]?[0-9]+", timestamp):
        raise WxError("微信时间戳必须是整数。")
    try:
        return int(timestamp)
    except ValueError:
        raise WxError("微信时间戳过长。") from None


def check_signature(token: str, timestamp: str, nonce: str, signature: str, *extra: str,
                    now: float | None = None, window_s: int = 300) -> None:
    """校验回调时间和签名。安全模式通过 extra 传入密文。"""
    if not token:
        raise WxError("微信令牌不能为空。")
    sent = _timestamp_value(timestamp)
    current = time.time() if now is None else now
    if not current - window_s <= sent <= current + window_s:
        raise WxError("微信时间戳超出允许的时间范围。")
    expected = sign(token, timestamp, nonce, *extra)
    if not isinstance(signature, str) or not signature.isascii() or not hmac.compare_digest(expected, signature):
        raise WxError("微信签名不匹配。")


def parse_xml(body: bytes | str, *, max_bytes: int = 64 * 1024) -> dict[str, str]:
    if len(body) > max_bytes:
        raise WxError("微信 XML 报文超过字节上限。")
    try:
        if isinstance(body, str) and len(body.encode("utf-8")) > max_bytes:
            raise WxError("微信 XML 报文超过字节上限。")
        root = ElementTree.fromstring(body, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (DefusedXmlException, ParseError, ValueError, LookupError):
        raise WxError("微信 XML 报文格式不合法或含有禁止的声明。") from None
    if root.tag != "xml":
        raise WxError("微信报文的根元素必须是 xml。")
    return {child.tag: (child.text or "").strip() for child in root}


def _decode_base64(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except ValueError:
        raise WxError("微信协议字段的 Base64 编码无效。") from None


class MsgCrypt:
    """按 WXBizMsgCrypt 协议加解密单个公众号的消息。"""

    def __init__(self, token: str, encoding_aes_key: str, appid: str):
        if not token:
            raise WxError("微信令牌不能为空。")
        if len(encoding_aes_key) != 43:
            raise WxError("微信 EncodingAESKey 必须是 43 位。")
        key = _decode_base64(encoding_aes_key + "=")
        if len(key) != 32:
            raise WxError("微信 AES 密钥必须是 32 字节。")
        self._cipher = Cipher(algorithms.AES(key), modes.CBC(key[:16]))
        self._token = token
        self._appid = appid.encode("utf-8")

    def encrypt(self, text: str, *, random16: bytes | None = None) -> str:
        prefix = secrets.token_bytes(16) if random16 is None else random16
        if len(prefix) != 16:
            raise WxError("微信消息的随机前缀必须是 16 字节。")
        message = text.encode("utf-8")
        frame = prefix + len(message).to_bytes(4, "big") + message + self._appid
        pad = 32 - len(frame) % 32
        encryptor = self._cipher.encryptor()
        encrypted = encryptor.update(frame + bytes([pad]) * pad) + encryptor.finalize()
        return base64.b64encode(encrypted).decode("ascii")

    def decrypt(self, encrypt_b64: str) -> str:
        encrypted = _decode_base64(encrypt_b64)
        if not encrypted or len(encrypted) % 32:
            raise WxError("微信密文长度无效。")
        decryptor = self._cipher.decryptor()
        padded = decryptor.update(encrypted) + decryptor.finalize()
        pad = padded[-1]
        if not 1 <= pad <= 32 or padded[-pad:] != bytes([pad]) * pad:
            raise WxError("微信密文的补位无效。")
        frame = padded[:-pad]
        if len(frame) < 20:
            raise WxError("微信密文缺少消息头。")
        end = 20 + int.from_bytes(frame[16:20], "big")
        if end > len(frame):
            raise WxError("微信密文中的消息长度越界。")
        if frame[end:] != self._appid:
            raise WxError("微信密文中的 AppID 不匹配。")
        try:
            return frame[20:end].decode("utf-8")
        except UnicodeDecodeError:
            raise WxError("微信消息正文不是有效的 UTF-8 文本。") from None

    def decrypt_message(self, body: bytes | str, *, msg_signature: str, timestamp: str, nonce: str,
                        now: float | None = None, window_s: int = 300) -> str:
        encrypted = parse_xml(body).get("Encrypt")
        if not encrypted:
            raise WxError("微信报文缺少 Encrypt 密文。")
        check_signature(self._token, timestamp, nonce, msg_signature, encrypted, now=now, window_s=window_s)
        return self.decrypt(encrypted)

    def encrypt_reply(self, reply_xml: str, *, timestamp: str, nonce: str) -> str:
        _timestamp_value(timestamp)
        encrypted = self.encrypt(reply_xml)
        signature = sign(self._token, timestamp, nonce, encrypted)
        return (f"<xml><Encrypt>{cdata(encrypted)}</Encrypt><MsgSignature>{cdata(signature)}</MsgSignature>"
                f"<TimeStamp>{timestamp}</TimeStamp><Nonce>{cdata(nonce)}</Nonce></xml>")


def cdata(text: str) -> str:
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _reply_header(to_user: str, from_user: str, create_time: int | None, msg_type: str) -> str:
    created = int(time.time()) if create_time is None else create_time
    return (f"<xml><ToUserName>{cdata(to_user)}</ToUserName><FromUserName>{cdata(from_user)}</FromUserName>"
            f"<CreateTime>{created:d}</CreateTime><MsgType>{cdata(msg_type)}</MsgType>")


def text_reply(to_user: str, from_user: str, content: str, *, create_time: int | None = None) -> str:
    header = _reply_header(to_user, from_user, create_time, "text")
    return f"{header}<Content>{cdata(content)}</Content></xml>"


def news_reply(to_user: str, from_user: str, articles: list[dict], *, create_time: int | None = None) -> str:
    header = _reply_header(to_user, from_user, create_time, "news")
    items = []
    for article in articles[:8]:
        fields = [f"<{tag}>{cdata(article.get(tag.lower(), ''))}</{tag}>"
                  for tag in ("Title", "Description", "PicUrl", "Url")]
        items.append("<item>" + "".join(fields) + "</item>")
    return f"{header}<ArticleCount>{len(items)}</ArticleCount><Articles>{''.join(items)}</Articles></xml>"


def truncate_utf8(text: str, max_bytes: int = 2000) -> str:
    """按字节截断并为省略号预留三字节。截断时若连省略号也放不下，则返回空串。"""
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text
    if max_bytes < 3:
        return ""
    return data[:max_bytes - 3].decode("utf-8", errors="ignore") + "…"
