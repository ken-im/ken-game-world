"""테스트 공통 설정.

DB 테스트는 로컬 임시 PostgreSQL(pgserver)에서 실행한다. 운영 DB에는 접속하지 않는다.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import text

_ENV = dotenv_values(Path(__file__).resolve().parents[1] / ".env")

# 어떤 테스트도 .env의 운영 DB에 접속하지 못하게 막는다
os.environ["DATABASE_URL"] = "postgresql://tests-must-not-connect.invalid/none"

from kgw.db.database import get_engine, session_scope
from kgw.db.models import AppUser, Base
from kgw.services.passwords import hash_password

MakeUser = Callable[..., int]


@pytest.fixture(scope="session")
def _test_engine() -> Iterator[None]:
    url = os.getenv("TEST_DATABASE_URL") or _ENV.get("TEST_DATABASE_URL")
    if url:
        if url == _ENV.get("DATABASE_URL"):
            pytest.exit("TEST_DATABASE_URL이 운영 DATABASE_URL과 같습니다.", returncode=1)
        yield from _use_database(url)
        return

    pgserver = pytest.importorskip("pgserver")
    data_dir = Path(tempfile.mkdtemp(prefix="kgw-test-pg-"))
    server = pgserver.get_server(data_dir, cleanup_mode="stop")
    try:
        yield from _use_database(server.get_uri())
    finally:
        server.cleanup()
        shutil.rmtree(data_dir, ignore_errors=True)


def _use_database(url: str) -> Iterator[None]:
    os.environ["DATABASE_URL"] = url
    get_engine.cache_clear()
    Base.metadata.create_all(get_engine())
    yield
    get_engine().dispose()


@pytest.fixture
def db(_test_engine: None) -> None:
    """빈 DB."""
    tables = ", ".join(Base.metadata.tables)
    with session_scope() as session:
        session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def make_user(db: None) -> MakeUser:
    """사용자를 만들고 user_id를 반환하는 함수."""
    password_hash = hash_password("pw")

    def _make(login_id: str, nickname: str | None = None, is_active: bool = True) -> int:
        with session_scope() as session:
            user = AppUser(
                login_id=login_id,
                password_hash=password_hash,
                default_nickname=nickname or login_id,
                is_active=is_active,
            )
            session.add(user)
            session.flush()
            return user.user_id

    return _make
