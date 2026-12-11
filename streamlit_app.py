"""Ken's Game World 진입점.

실행: `uv run streamlit run streamlit_app.py`
"""

from __future__ import annotations

import logging
import os

import streamlit as st
from sqlalchemy.exc import OperationalError

from kgw.db.database import healthcheck
from kgw.logging_config import setup_logging
from kgw.views import lobby, login, room, session
from kgw.views.common import escape

logger = logging.getLogger(__name__)


def _load_secrets() -> None:
    """Streamlit Cloud의 Secrets를 환경변수로 옮긴다. 이미 있는 환경변수는 그대로 둔다."""
    try:
        url = st.secrets.get("DATABASE_URL")
    except FileNotFoundError:  # 로컬에 secrets.toml이 없으면 .env를 사용한다
        return
    if url:
        os.environ.setdefault("DATABASE_URL", str(url))


@st.cache_resource(show_spinner="게임 서버를 준비하고 있습니다...")
def _wait_for_database() -> None:
    """앱이 시작될 때 한 번, DB가 깨어날 때까지 기다린다."""
    if not healthcheck():
        raise ConnectionError("DB에 접속하지 못했습니다.")


def _render_sidebar(nickname: str) -> None:
    with st.sidebar:
        st.markdown(f"**{escape(nickname)}** 님")
        st.button("로그아웃", on_click=session.logout)


def main() -> None:
    st.set_page_config(page_title="Ken's Game World", page_icon="🎮", layout="centered")
    setup_logging()
    _load_secrets()
    try:
        _wait_for_database()
        nickname = session.nickname()
        if nickname is None:
            login.render()
            return
        _render_sidebar(nickname)
        room_id = session.room_id()
        if room_id is None:
            lobby.render()
        else:
            room.render(room_id)
    except (OperationalError, ConnectionError):
        logger.exception("DB 오류")
        st.error("게임 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.")
        st.button("다시 시도")


main()
