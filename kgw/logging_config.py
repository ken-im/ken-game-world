"""로깅 설정. Streamlit Cloud에서는 파일이 보존되지 않으므로 콘솔에만 남긴다."""

from __future__ import annotations

import logging

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """루트 로거를 설정한다. 이미 설정되어 있으면 아무것도 하지 않는다."""
    logging.basicConfig(level=level, format=LOG_FORMAT)
