"""테이블을 생성한다. 이미 있으면 그대로 둔다.

실행: `uv run python -m scripts.init_db`
"""

from __future__ import annotations

import logging

from kgw.db.database import get_engine, healthcheck
from kgw.db.models import Base
from kgw.logging_config import setup_logging

logger = logging.getLogger(__name__)


def main() -> None:
    setup_logging()
    if not healthcheck():
        raise SystemExit("DB에 접속하지 못해 초기화를 중단합니다.")
    Base.metadata.create_all(get_engine())
    logger.info("테이블 생성/확인 완료: %s", ", ".join(Base.metadata.tables))


if __name__ == "__main__":
    main()
