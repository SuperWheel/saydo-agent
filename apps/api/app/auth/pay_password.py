"""本地演示支付密码。只配置加盐校验值，绑定到生成时的演示账户。"""

import hashlib
import hmac
import re
import secrets
from getpass import getpass

from ..config import get_settings

UNAVAILABLE = "本人尚未配置演示支付密码，请改用模拟人脸识别"
_FORMAT = re.compile(r"v1:([0-9]+):([0-9a-f]{32}):([0-9a-f]{64})")


def _derive(user_id: int, value: str, salt: bytes) -> bytes:
    return hashlib.scrypt(value.encode(), salt=str(user_id).encode() + b":" + salt,
                          n=2 ** 15, r=8, p=1, dklen=32, maxmem=64 * 1024 ** 2)


def make_verifier(user_id: int, value: str) -> str:
    if not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError("请输入六位数字演示支付密码")
    salt = secrets.token_bytes(16)
    return f"v1:{user_id}:{salt.hex()}:{_derive(user_id, value, salt).hex()}"


def _configured(user_id: int):
    settings = get_settings()
    match = _FORMAT.fullmatch(settings.demo_pay_password_hash)
    if settings.demo_mode and match and match[1] == str(user_id):
        return match
    return None


def available(user_id: int) -> bool:
    return _configured(user_id) is not None


def verify(user_id: int, value: str) -> bool:
    match = _configured(user_id)
    if not match or not re.fullmatch(r"[0-9]{6}", value):
        return False
    return hmac.compare_digest(_derive(user_id, value, bytes.fromhex(match[2])), bytes.fromhex(match[3]))


if __name__ == "__main__":
    password = getpass("输入本人独立的六位演示支付密码：")
    if password != getpass("再次输入："):
        raise SystemExit("两次输入不一致")
    try:
        print("DEMO_PAY_PASSWORD_HASH=" + make_verifier(get_settings().demo_user_id, password))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
