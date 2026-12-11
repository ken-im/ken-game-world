"""CSV 파일로 참가자 계정을 일괄 등록한다. 여러 번 실행해도 안전하다.

CSV 형식: login_id,password,nickname (첫 줄은 제목)

실행: `uv run python -m scripts.seed_users --file users.local.csv`
      기존 계정의 비밀번호도 CSV 값으로 바꾸려면 `--update-password`를 추가한다.
"""

from __future__ import annotations

import argparse
import csv
import logging
from pathlib import Path

from sqlalchemy import select

from kgw import config
from kgw.db.database import session_scope
from kgw.db.models import AppUser
from kgw.logging_config import setup_logging
from kgw.services.passwords import hash_password

logger = logging.getLogger(__name__)

_LOGIN_ID_MAX_LENGTH = 30


def read_accounts(path: Path) -> list[dict[str, str]]:
    """CSV를 읽어 검증한다. 엑셀에서 저장한 UTF-8(BOM) 파일도 읽는다."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = {"login_id", "password"} - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"CSV에 필요한 열이 없습니다: {', '.join(sorted(missing))}")
        # 첫 줄은 제목이므로 데이터는 2번째 줄부터
        rows = [
            (no, {k: (v or "").strip() for k, v in row.items() if k})
            for no, row in enumerate(reader, start=2)
        ]

    seen: set[str] = set()
    for no, row in rows:
        login_id = row["login_id"]
        if not login_id or not row["password"]:
            raise SystemExit(f"{no}번째 줄: 아이디와 비밀번호는 필수입니다.")
        if len(login_id) > _LOGIN_ID_MAX_LENGTH:
            raise SystemExit(f"{no}번째 줄: 아이디는 {_LOGIN_ID_MAX_LENGTH}자 이내여야 합니다.")
        if len(row.get("nickname", "")) > config.NICKNAME_MAX_LENGTH:
            raise SystemExit(f"{no}번째 줄: 별칭은 {config.NICKNAME_MAX_LENGTH}자 이내여야 합니다.")
        if login_id in seen:
            raise SystemExit(f"{no}번째 줄: 아이디 '{login_id}'가 중복됩니다.")
        seen.add(login_id)
    return [row for _, row in rows]


def seed(accounts: list[dict[str, str]], update_password: bool) -> tuple[int, int]:
    """계정을 등록하고 (신규 수, 비밀번호 변경 수)를 반환한다."""
    created = updated = 0
    with session_scope() as session:
        for account in accounts:
            user = session.scalar(select(AppUser).where(AppUser.login_id == account["login_id"]))
            if user is None:
                session.add(
                    AppUser(
                        login_id=account["login_id"],
                        password_hash=hash_password(account["password"]),
                        default_nickname=account.get("nickname") or None,
                    )
                )
                created += 1
            elif update_password:
                user.password_hash = hash_password(account["password"])
                updated += 1
    return created, updated


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description="참가자 계정 일괄 등록")
    parser.add_argument("--file", type=Path, required=True, help="계정 CSV 파일")
    parser.add_argument(
        "--update-password", action="store_true", help="기존 계정의 비밀번호도 CSV 값으로 변경"
    )
    args = parser.parse_args()

    accounts = read_accounts(args.file)
    created, updated = seed(accounts, args.update_password)
    logger.info("완료: 전체 %d건, 신규 %d건, 비밀번호 변경 %d건", len(accounts), created, updated)


if __name__ == "__main__":
    main()
