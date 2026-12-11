"""로그인 확인과 별칭 저장."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import func, select

from kgw import config
from kgw.db.database import session_scope
from kgw.db.models import AppUser
from kgw.errors import GameError
from kgw.services.passwords import DUMMY_HASH, verify_password

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserInfo:
    user_id: int
    login_id: str
    nickname: str | None  # 최근 사용 별칭


def authenticate(login_id: str, password: str) -> UserInfo | None:
    """아이디와 비밀번호가 맞고 활성 계정이면 사용자 정보를, 아니면 None을 반환한다."""
    with session_scope() as session:
        user = session.scalar(select(AppUser).where(AppUser.login_id == login_id.strip()))
        # 아이디가 없어도 해시를 계산해, 응답 시간으로 아이디 존재 여부가 드러나지 않게 한다
        password_ok = verify_password(password, user.password_hash if user else DUMMY_HASH)
        if user is None or not password_ok or not user.is_active:
            logger.info("로그인 실패")
            return None
        user.last_login_at = func.now()
        logger.info("로그인 성공: user_id=%d", user.user_id)
        return UserInfo(user.user_id, user.login_id, user.default_nickname)


def save_nickname(user_id: int, nickname: str) -> str:
    """별칭을 검증해 저장하고, 정리된 별칭을 반환한다."""
    cleaned = nickname.strip()
    if not 1 <= len(cleaned) <= config.NICKNAME_MAX_LENGTH:
        raise GameError(f"별칭은 1~{config.NICKNAME_MAX_LENGTH}자로 입력해 주세요.")
    with session_scope() as session:
        user = session.get_one(AppUser, user_id)
        user.default_nickname = cleaned
    return cleaned
