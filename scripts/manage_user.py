"""계정을 비활성화/활성화하거나 비밀번호를 재설정한다.

실행: `uv run python -m scripts.manage_user disable player01`
      `uv run python -m scripts.manage_user enable player01`
      `uv run python -m scripts.manage_user reset-password player01`
"""

from __future__ import annotations

import argparse
import logging
from getpass import getpass

from sqlalchemy import select

from kgw.db.database import session_scope
from kgw.db.models import AppUser
from kgw.logging_config import setup_logging
from kgw.services.passwords import hash_password

logger = logging.getLogger(__name__)


def _ask_new_password() -> str:
    password = getpass("새 비밀번호: ")
    if not password:
        raise SystemExit("비밀번호를 입력해야 합니다.")
    if password != getpass("새 비밀번호 확인: "):
        raise SystemExit("두 비밀번호가 다릅니다.")
    return password


def apply_action(action: str, login_id: str, new_password: str | None = None) -> None:
    with session_scope() as session:
        user = session.scalar(select(AppUser).where(AppUser.login_id == login_id))
        if user is None:
            raise SystemExit(f"없는 아이디입니다: {login_id}")
        if action == "reset-password":
            assert new_password is not None
            user.password_hash = hash_password(new_password)
        else:
            user.is_active = action == "enable"
    logger.info("완료: %s %s", action, login_id)


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description="참가자 계정 관리")
    parser.add_argument("action", choices=["disable", "enable", "reset-password"])
    parser.add_argument("login_id")
    args = parser.parse_args()

    password = _ask_new_password() if args.action == "reset-password" else None
    apply_action(args.action, args.login_id, password)


if __name__ == "__main__":
    main()
