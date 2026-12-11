"""로그인 화면. 1단계: 아이디와 비밀번호, 2단계: 별칭."""

from __future__ import annotations

import streamlit as st

from kgw import config
from kgw.errors import GameError
from kgw.services import auth
from kgw.services.auth import UserInfo
from kgw.views import session


def render() -> None:
    st.title("🎮 Ken's Game World")
    user = session.user()
    if user is None:
        _render_credentials()
    else:
        _render_nickname(user)


def _render_credentials() -> None:
    with st.form("login_form", width=420):
        login_id = st.text_input("아이디", max_chars=30)
        password = st.text_input("비밀번호", type="password")
        submitted = st.form_submit_button("로그인", type="primary")
    if not submitted:
        return
    user = auth.authenticate(login_id, password)
    if user is None:
        st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
        return
    session.set_user(user)
    st.rerun()


def _render_nickname(user: UserInfo) -> None:
    with st.form("nickname_form", width=420):
        value = st.text_input(
            "게임에서 사용할 별칭",
            value=(user.nickname or "")[: config.NICKNAME_MAX_LENGTH],
            max_chars=config.NICKNAME_MAX_LENGTH,
        )
        submitted = st.form_submit_button("입장", type="primary")
    if not submitted:
        return
    try:
        nickname = auth.save_nickname(user.user_id, value)
    except GameError as error:
        st.error(str(error))
        return
    session.set_nickname(nickname)
    st.rerun()
