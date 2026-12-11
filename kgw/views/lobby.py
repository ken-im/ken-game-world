"""로비: 게임 선택, 방 목록, 방 만들기, 내 방.

V1_방 만들기에 게임별 옵션 선택 추가 (벽바둑 Ⅱ: 시간 제한·선 플레이어·벽 부수기)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import streamlit as st

from kgw import config
from kgw.db.models import RoomStatus
from kgw.games.base import game_options
from kgw.games.registry import GAMES, get_rules
from kgw.services import room_service
from kgw.services.room_service import RoomSummary
from kgw.views import polling, session
from kgw.views.common import auto_refresh, escape, resume_button

_KST = timezone(timedelta(hours=9))


def render() -> None:
    interval = polling.interval_for(polling.LOBBY, session.idle_seconds())
    auto_refresh(_render_lobby, interval)(interval)


def _render_lobby(interval: int | None) -> None:
    """자동 갱신되는 fragment."""
    if session.room_id() is not None:  # 방을 만들었거나 입장한 직후
        st.rerun()
    if polling.interval_for(polling.LOBBY, session.idle_seconds()) != interval:
        st.rerun()

    session.show_flash()
    st.title("🎮 Ken's Game World")
    my_room = room_service.find_active_room(session.user_id())
    if my_room is not None:
        _render_my_room(my_room)

    game_key = st.radio(
        "게임 선택",
        options=list(GAMES),
        format_func=lambda key: get_rules(key).display_name,
        horizontal=True,
        on_change=session.touch,
    )
    _render_create_form(game_key)
    _render_room_list(game_key, interval)


def _render_my_room(room: RoomSummary) -> None:
    game = get_rules(room.game_key).display_name
    status = "상대를 기다리는 중" if room.status == RoomStatus.WAITING else "대국 중"
    with st.container(border=True):
        st.markdown(f"**내 방** · {game} · {escape(room.title)} · {status}")
        st.button("이어서 하기", type="primary", on_click=session.enter_room, args=(room.room_id,))


def _render_create_form(game_key: str) -> None:
    with st.form("create_room_form", clear_on_submit=True):
        title = st.text_input(
            "방 제목",
            placeholder=f"{session.nickname()}의 방",
            max_chars=config.ROOM_TITLE_MAX_LENGTH,
        )
        options = {}
        for spec in game_options(get_rules(game_key)):
            labels = dict(spec.choices)
            options[spec.key] = st.radio(
                spec.label,
                options=[value for value, _ in spec.choices],
                index=[value for value, _ in spec.choices].index(spec.default),
                format_func=lambda value, labels=labels: labels[value],
                horizontal=True,
                key=f"option_{game_key}_{spec.key}",
            )
        submitted = st.form_submit_button("방 만들기", type="primary")
    if submitted:
        room_id = session.run_action(
            room_service.create_room, session.user_id(), game_key, title, options
        )
        if room_id is not None:
            session.enter_room(room_id)
        st.rerun()


def _render_room_list(game_key: str, interval: int | None) -> None:
    st.subheader("대기 중인 방")
    if interval is None:
        resume_button()
    else:
        st.button("새로고침", on_click=session.touch)

    rooms = room_service.list_waiting_rooms(game_key)
    if not rooms:
        st.caption("대기 중인 방이 없습니다. 방을 만들어 보세요.")
    for room in rooms:
        info, action = st.columns([5, 1], vertical_alignment="center")
        info.markdown(
            f"**{escape(room.title)}** · 방장 {escape(room.host_nickname)} · "
            f"{_time_text(room.created_at)}{_options_text(room)}"
        )
        action.button(
            "입장",
            key=f"join_{room.room_id}",
            on_click=_join,
            args=(room.room_id,),
            width="stretch",
        )


def _join(room_id: int) -> None:
    if session.run_action(room_service.join_room, session.user_id(), room_id) is not None:
        session.enter_room(room_id)


def _options_text(room: RoomSummary) -> str:
    """방 옵션을 '시간 제한 60초 · 선 추첨'처럼 보여 준다."""
    parts = []
    for spec in game_options(get_rules(room.game_key)):
        if spec.key in room.options:
            value = dict(spec.choices).get(room.options[spec.key])
            if value is not None:
                parts.append(f"{spec.label} {value}")
    return f"  \n{' · '.join(parts)}" if parts else ""


def _time_text(value: datetime) -> str:
    return value.astimezone(_KST).strftime("%H:%M")
