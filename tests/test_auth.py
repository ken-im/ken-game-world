from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from kgw.errors import GameError
from kgw.services import auth
from scripts import manage_user, seed_users

MakeUser = Callable[..., int]


def test_login(make_user: MakeUser) -> None:
    user_id = make_user("alice", "앨리스")
    user = auth.authenticate(" alice ", "pw")
    assert user == auth.UserInfo(user_id, "alice", "앨리스")


def test_login_is_refused(make_user: MakeUser) -> None:
    make_user("alice")
    make_user("off", is_active=False)
    assert auth.authenticate("alice", "wrong") is None
    assert auth.authenticate("nobody", "pw") is None
    assert auth.authenticate("off", "pw") is None


def test_nickname_is_trimmed_and_remembered(make_user: MakeUser) -> None:
    user_id = make_user("alice")
    assert auth.save_nickname(user_id, "  새별칭 ") == "새별칭"
    user = auth.authenticate("alice", "pw")
    assert user is not None and user.nickname == "새별칭"


@pytest.mark.parametrize("nickname", ["", "   ", "가" * 13])
def test_invalid_nickname(make_user: MakeUser, nickname: str) -> None:
    user_id = make_user("alice")
    with pytest.raises(GameError):
        auth.save_nickname(user_id, nickname)


def test_seed_users_is_idempotent(db: None, tmp_path: Path) -> None:
    path = tmp_path / "users.csv"
    path.write_text("login_id,password,nickname\nken,pw1,켄\np1,pw2,\n", encoding="utf-8-sig")
    assert seed_users.seed(seed_users.read_accounts(path), False) == (2, 0)

    path.write_text("login_id,password,nickname\nken,changed,켄\np1,pw2,\n", encoding="utf-8")
    accounts = seed_users.read_accounts(path)
    assert seed_users.seed(accounts, False) == (0, 0)
    assert auth.authenticate("ken", "pw1") is not None
    assert seed_users.seed(accounts, True) == (0, 2)
    assert auth.authenticate("ken", "changed") is not None


@pytest.mark.parametrize(
    "content",
    ["id,password\nken,pw\n", "login_id,password\nken,\n", "login_id,password\nken,a\nken,b\n"],
    ids=["열 없음", "비밀번호 없음", "아이디 중복"],
)
def test_seed_users_rejects_bad_csv(tmp_path: Path, content: str) -> None:
    path = tmp_path / "users.csv"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit):
        seed_users.read_accounts(path)


def test_manage_user(make_user: MakeUser) -> None:
    make_user("alice")
    manage_user.apply_action("disable", "alice")
    assert auth.authenticate("alice", "pw") is None
    manage_user.apply_action("enable", "alice")
    manage_user.apply_action("reset-password", "alice", "new")
    assert auth.authenticate("alice", "pw") is None
    assert auth.authenticate("alice", "new") is not None
