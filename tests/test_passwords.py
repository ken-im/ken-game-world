from __future__ import annotations

from kgw.services.passwords import hash_password, verify_password


def test_verify() -> None:
    stored = hash_password("비밀번호1")
    assert verify_password("비밀번호1", stored)
    assert not verify_password("비밀번호2", stored)


def test_hash_is_salted_and_does_not_contain_password() -> None:
    first, second = hash_password("secret"), hash_password("secret")
    assert first != second
    assert "secret" not in first
    assert len(first) <= 255
