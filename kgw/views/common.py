"""여러 화면에서 함께 쓰는 화면 요소."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import wraps

import streamlit as st
from sqlalchemy.exc import OperationalError

from kgw.views import session

logger = logging.getLogger(__name__)

_MARKDOWN_SPECIALS = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|~:$&])")


def escape(value: str) -> str:
    """사용자가 입력한 글자가 마크다운으로 해석되지 않게 한다."""
    return _MARKDOWN_SPECIALS.sub(r"\\\1", value)


def auto_refresh[**P](render: Callable[P, None], interval: int | None) -> Callable[P, None]:
    """화면을 그리는 함수를 자동 갱신되는 fragment로 만든다. interval이 None이면 갱신하지 않는다."""

    @wraps(render)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            render(*args, **kwargs)
        except OperationalError:
            logger.warning("화면 갱신 중 DB 오류", exc_info=True)
            st.warning("연결이 불안정합니다. 잠시 후 다시 시도합니다.")

    return st.fragment(guarded, run_every=interval)


def resume_button() -> None:
    """자동 갱신이 멈췄을 때 다시 시작하는 버튼."""
    st.info("자동 갱신이 멈췄습니다.")
    st.button("이어서 보기", on_click=session.touch, type="primary")
