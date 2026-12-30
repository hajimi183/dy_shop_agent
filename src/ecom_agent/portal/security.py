"""密码哈希、邀请码与浏览器上下文加密。"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from typing import Any

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

from ecom_agent.portal.settings import portal_settings

_PBKDF2_ITERATIONS = 200_000
_STATE_PREFIX = b"v1"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    salt = bytes.fromhex(salt_hex)
    expected = bytes.fromhex(digest_hex)
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return hmac.compare_digest(actual, expected)


def new_invite_code() -> str:
    # 8 位大写十六进制，便于管理员口述/复制
    return secrets.token_hex(4).upper()


def _state_key() -> bytes:
    secret = portal_settings.state_secret.strip()
    if not secret:
        raise RuntimeError("缺少 PORTAL_STATE_SECRET，无法加密/解密浏览器上下文")
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_state(state: dict[str, Any]) -> bytes:
    payload = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    nonce = get_random_bytes(12)
    cipher = AES.new(_state_key(), AES.MODE_GCM, nonce=nonce)
    ciphertext, tag = cipher.encrypt_and_digest(payload)
    return _STATE_PREFIX + nonce + tag + ciphertext


def decrypt_state(blob: bytes) -> dict[str, Any]:
    if not blob or not blob.startswith(_STATE_PREFIX):
        raise ValueError("浏览器上下文密文格式不正确")
    body = blob[len(_STATE_PREFIX) :]
    nonce, tag, ciphertext = body[:12], body[12:28], body[28:]
    cipher = AES.new(_state_key(), AES.MODE_GCM, nonce=nonce)
    payload = cipher.decrypt_and_verify(ciphertext, tag)
    return json.loads(payload.decode("utf-8"))
