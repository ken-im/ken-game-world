"""Neon DB(PostgreSQL) 연결과 트랜잭션 관리."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# Neon 콜드 스타트 재시도 설정
_HEALTHCHECK_RETRIES = 3
_HEALTHCHECK_RETRY_DELAY = 5  # 초


def get_database_url() -> URL:
    """환경변수 `DATABASE_URL`을 읽어 psycopg(v3) 드라이버로 보정해 반환한다."""
    load_dotenv()
    raw = os.getenv("DATABASE_URL")
    if not raw:
        raise RuntimeError("DATABASE_URL이 설정되지 않았습니다. .env 또는 Secrets를 확인하세요.")
    url = make_url(raw)
    if url.drivername in ("postgresql", "postgres"):
        url = url.set(drivername="postgresql+psycopg")
    return url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """엔진을 처음 사용할 때 한 번만 만든다."""
    return create_engine(
        get_database_url(),
        pool_pre_ping=True,  # Neon이 끊은 유휴 연결을 감지해 다시 연결
        pool_recycle=300,
        pool_size=10,  # 동시 접속 20명 기준. 초과분은 잠시 더 연결했다가 끊는다
        max_overflow=10,
        connect_args={
            "connect_timeout": 15,
            # Neon 풀러(PgBouncer)를 거칠 때 prepared statement 오류를 막는다
            "prepare_threshold": None,
        },
    )


@contextmanager
def session_scope() -> Iterator[Session]:
    """트랜잭션 하나를 연다. 정상 종료하면 커밋, 예외가 나면 롤백한다."""
    with Session(get_engine(), expire_on_commit=False) as session, session.begin():
        yield session


def healthcheck(
    retries: int = _HEALTHCHECK_RETRIES, delay: float = _HEALTHCHECK_RETRY_DELAY
) -> bool:
    """DB에 접속할 수 있는지 확인한다. 콜드 스타트에 대비해 재시도한다."""
    for attempt in range(1, retries + 1):
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except OperationalError:
            logger.warning("DB 접속 실패 (시도 %d/%d)", attempt, retries, exc_info=True)
            if attempt < retries:
                time.sleep(delay)
    return False
