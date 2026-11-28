import base64
import hashlib
import os

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from defusedxml.ElementTree import fromstring

from app.channels.wxcrypto import (
    MsgCrypt, WxError, check_signature, news_reply, parse_xml, sign,
    text_reply, truncate_utf8,
)


TOKEN = "test-token"
TIMESTAMP = "1700000000"
NONCE = "42"
APPID = "wx123456"


@pytest.fixture
def encoding_key():
    return base64.b64encode(os.urandom(32)).decode("ascii")[:-1]


@pytest.fixture
def crypt(encoding_key):
    return MsgCrypt(TOKEN, encoding_key, APPID)


@pytest.mark.parametrize("extra", [(), ("abcdef==",)])
def test_sign(extra):
    parts = sorted([TOKEN, TIMESTAMP, NONCE, *extra])
    expected = hashlib.sha1("".join(parts).encode()).hexdigest()
    assert sign(TOKEN, TIMESTAMP, NONCE, *extra) == expected


@pytest.mark.parametrize("offset", [-300, 0, 300])
def test_check_signature_accepts_window_edges(offset):
    signature = sign(TOKEN, TIMESTAMP, NONCE)
    check_signature(TOKEN, TIMESTAMP, NONCE, signature, now=int(TIMESTAMP) + offset)


@pytest.mark.parametrize("token,timestamp,offset,signature", [
    (TOKEN, TIMESTAMP, 0, "incorrect"),
    (TOKEN, TIMESTAMP, 0, "非法"),
    ("", TIMESTAMP, 0, None),
    (TOKEN, TIMESTAMP, -301, None),
    (TOKEN, TIMESTAMP, 301, None),
    (TOKEN, "not-a-time", 0, None),
])
def test_check_signature_rejects_invalid_input(token, timestamp, offset, signature):
    if signature is None:
        signature = sign(token, timestamp, NONCE)
    with pytest.raises(WxError):
        check_signature(token, timestamp, NONCE, signature, now=int(TIMESTAMP) + offset)


@pytest.mark.parametrize("timestamp,signature", [(None, "invalid"), (TIMESTAMP, None)])
def test_check_signature_rejects_missing_values(timestamp, signature):
    with pytest.raises(WxError):
        check_signature(TOKEN, timestamp, NONCE, signature, now=int(TIMESTAMP))


def test_parse_xml_reads_direct_fields():
    message = ("<xml><ToUserName>official</ToUserName><FromUserName>subscriber</FromUserName>"
               "<CreateTime>123</CreateTime><MsgType>text</MsgType><Content><![CDATA[  你好  ]]></Content>"
               "<MsgId>456</MsgId><Empty/><Nested><Child>value</Child></Nested></xml>")
    assert parse_xml(message.encode()) == {
        "ToUserName": "official", "FromUserName": "subscriber", "CreateTime": "123",
        "MsgType": "text", "Content": "你好", "MsgId": "456", "Empty": "", "Nested": "",
    }


@pytest.mark.parametrize("body", [
    "<!DOCTYPE xml><xml/>",
    '<!DOCTYPE xml [<!ENTITY lol "lol"><!ENTITY lol1 "&lol;&lol;">]><xml/>',
    '<!DOCTYPE xml [<!ENTITY external SYSTEM "file:///etc/passwd">]><xml/>',
    "<other/>", "<xml><Content></xml>", b"<xml>\xff</xml>",
    b'<?xml version="1.0" encoding="unknown-encoding"?><xml/>',
])
def test_parse_xml_rejects_invalid_or_forbidden_xml(body):
    with pytest.raises(WxError):
        parse_xml(body)


@pytest.mark.parametrize("body", ["<xml>中</xml>", "<xml>中</xml>".encode()])
def test_parse_xml_counts_utf8_bytes(body):
    size = len("<xml>中</xml>".encode())
    assert parse_xml(body, max_bytes=size) == {}
    with pytest.raises(WxError):
        parse_xml(body, max_bytes=size - 1)


def test_encrypt_decrypt_round_trip(crypt):
    text = "<xml><Content>你好，微信！</Content></xml>"
    assert crypt.decrypt(crypt.encrypt(text)) == text


def _cipher(encoding_key):
    key = base64.b64decode(encoding_key + "=")
    return Cipher(algorithms.AES(key), modes.CBC(key[:16]))


@pytest.mark.parametrize("message", ["中A", "你好，微信", ""])
def test_encrypt_matches_wire_layout(crypt, encoding_key, message):
    prefix = bytes(range(16))
    ciphertext = base64.b64decode(crypt.encrypt(message, random16=prefix), validate=True)
    decryptor = _cipher(encoding_key).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()

    content = message.encode("utf-8")
    frame = prefix + len(content).to_bytes(4, "big") + content + APPID.encode()
    expected_pad = 32 - len(frame) % 32
    assert len(padded) % 32 == 0
    assert padded == frame + bytes([expected_pad]) * expected_pad


def test_decrypt_rejects_other_appid(crypt, encoding_key):
    other = MsgCrypt(TOKEN, encoding_key, "wx-other")
    with pytest.raises(WxError, match="AppID"):
        other.decrypt(crypt.encrypt("同一把密钥"))


def test_decrypt_rejects_changed_ciphertext(crypt):
    encrypted = bytearray(base64.b64decode(crypt.encrypt("消息")))
    encrypted[-17] ^= 0x80
    with pytest.raises(WxError, match="补位"):
        crypt.decrypt(base64.b64encode(encrypted).decode())


@pytest.mark.parametrize("padded", [
    bytes(32), bytes(31) + b"!", bytes(31) + b"\x02",
    bytes([32]) * 32,
    bytes(16) + bytes.fromhex("ffffffff") + bytes([12]) * 12,
    bytes(16) + bytes.fromhex("00000001ff") + APPID.encode() + bytes([3]) * 3,
])
def test_decrypt_rejects_invalid_frames(crypt, encoding_key, padded):
    encryptor = _cipher(encoding_key).encryptor()
    encrypted = encryptor.update(padded) + encryptor.finalize()
    with pytest.raises(WxError):
        crypt.decrypt(base64.b64encode(encrypted).decode())


@pytest.mark.parametrize("encoded", ["invalid", "!" * 43, "A" * 42 + "="])
def test_invalid_encoding_key(encoded):
    with pytest.raises(WxError):
        MsgCrypt(TOKEN, encoded, APPID)


def test_decrypt_message(crypt):
    inner = "<xml><Content>早上好</Content></xml>"
    encrypted = crypt.encrypt(inner)
    outer = f"<xml><ToUserName>official</ToUserName><Encrypt>{encrypted}</Encrypt></xml>".encode()
    signature = sign(TOKEN, TIMESTAMP, NONCE, encrypted)
    args = dict(timestamp=TIMESTAMP, nonce=NONCE)
    assert crypt.decrypt_message(outer, msg_signature=signature, now=int(TIMESTAMP), **args) == inner
    with pytest.raises(WxError, match="签名"):
        crypt.decrypt_message(outer, msg_signature=sign(TOKEN, TIMESTAMP, NONCE), now=int(TIMESTAMP), **args)
    with pytest.raises(WxError, match="时间戳"):
        crypt.decrypt_message(outer, msg_signature=signature, now=int(TIMESTAMP) + 2, window_s=1, **args)
    with pytest.raises(WxError, match="Encrypt"):
        crypt.decrypt_message("<xml/>", msg_signature=signature, now=int(TIMESTAMP), **args)


def test_encrypt_reply(crypt):
    inner = text_reply("subscriber", "official", "收到", create_time=0)
    nonce = "nonce]]><extra/>"
    outer = crypt.encrypt_reply(inner, timestamp=TIMESTAMP, nonce=nonce)
    fields = parse_xml(outer)
    assert list(fields) == ["Encrypt", "MsgSignature", "TimeStamp", "Nonce"]
    assert fields["TimeStamp"] == TIMESTAMP
    assert fields["Nonce"] == nonce
    assert fields["MsgSignature"] == sign(TOKEN, TIMESTAMP, nonce, fields["Encrypt"])
    assert crypt.decrypt(fields["Encrypt"]) == inner


def test_text_reply_keeps_cdata_terminator_in_content():
    content = "]]><MsgType>news</MsgType>"
    reply = text_reply("subscriber", "official", content, create_time=0)
    assert list(parse_xml(reply).items()) == [
        ("ToUserName", "subscriber"), ("FromUserName", "official"), ("CreateTime", "0"),
        ("MsgType", "text"), ("Content", content),
    ]


@pytest.mark.parametrize("count", [0, 2, 9])
def test_news_reply(count):
    articles = [{"title": f"标题{i}]]>", "description": "摘要", "picurl": "cover", "url": "article"}
                for i in range(count)]
    if articles:
        articles[-1] = {}
    root = fromstring(news_reply("subscriber", "official", articles, create_time=42))
    assert [child.tag for child in root] == [
        "ToUserName", "FromUserName", "CreateTime", "MsgType", "ArticleCount", "Articles",
    ]
    assert [child.text for child in root[:4]] == ["subscriber", "official", "42", "news"]
    items = root.findall("./Articles/item")
    assert int(root.findtext("ArticleCount")) == len(items) == min(count, 8)
    for source, item in zip(articles[:8], items, strict=True):
        assert [field.tag for field in item] == ["Title", "Description", "PicUrl", "Url"]
        assert [field.text or "" for field in item] == [
            source.get(key, "") for key in ("title", "description", "picurl", "url")
        ]


def test_truncate_utf8():
    text = "银行🏦" * 300
    assert truncate_utf8(text, 12) == "银行…"
    result = truncate_utf8(text)
    assert result.endswith("…")
    assert len(result.encode()) <= 2000
    assert text.startswith(result[:-1])
    assert truncate_utf8("刚好", 6) == "刚好"
    assert truncate_utf8("银行", 2) == ""
