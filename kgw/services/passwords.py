"""비밀번호 해시와 검증 (PBKDF2-SHA256)."""

from __future__ import annotations

import hashlib
import hmac
import os

_ITERATIONS = 200_000
_SALT_BYTES = 16


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)


def hash_password(password: str) -> str:
    """`salt$hash` 형태(16진수)로 반환한다."""
    salt = os.urandom(_SALT_BYTES)
    return f"{salt.hex()}${_derive(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt_hex, _, hash_hex = stored.partition("$")
    expected = bytes.fromhex(hash_hex)
    return hmac.compare_digest(_derive(password, bytes.fromhex(salt_hex)), expected)


# 없는 아이디로 로그인할 때도 같은 시간이 걸리게 하기 위한 값
DUMMY_HASH = hash_password("")
