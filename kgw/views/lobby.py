"""로비: 게임 선택, 방 목록, 방 만들기, 내 방.

V1_방 만들기에 게임별 옵션 선택 추가 (벽바둑 Ⅱ: 시간 제한·선 플레이어·벽 부수기)
V2_게임 선택은 오목·벽바둑 Ⅱ. 벽바둑은 방을 만들 때 2·3·4인을 고른다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import streamlit as st

from kgw import config
from kgw.db.models import RoomStatus
from kgw.games.base import game_options
from kgw.games.registry import LOBBY, LobbyChoice, get_rules, lobby_choice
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

    selected = st.radio(
        "게임 선택",
        options=[choice.key for choice in LOBBY],
        format_func=lambda key: lobby_choice(key).label,
        horizontal=True,
        on_change=session.touch,
    )
    choice = lobby_choice(selected)
    _render_create_form(choice)
    _render_room_list(choice, interval)


def _render_my_room(room: RoomSummary) -> None:
    game = get_rules(room.game_key).display_name
    status = "상대를 기다리는 중" if room.status == RoomStatus.WAITING else "대국 중"
    with st.container(border=True):
        st.markdown(f"**내 방** · {game} · {escape(room.title)} · {status}")
        st.button("이어서 하기", type="primary", on_click=session.enter_room, args=(room.room_id,))


def _render_create_form(choice: LobbyChoice) -> None:
    rules = get_rules(choice.game_keys[0])
    player_counts = _player_counts(choice)
    with st.form("create_room_form", clear_on_submit=True):
        title = st.text_input(
            "방 제목",
            placeholder=f"{session.nickname()}의 방",
            max_chars=config.ROOM_TITLE_MAX_LENGTH,
        )
        players = None
        if player_counts is not None:
            players = st.radio(
                "인원",
                options=player_counts,
                index=0,
                format_func=lambda count: f"{count}인",
                horizontal=True,
                key=f"option_{choice.key}_players",
            )
        options = {}
        for spec in game_options(rules):
            labels = dict(spec.choices)
            options[spec.key] = st.radio(
                spec.label,
                options=[value for value, _ in spec.choices],
                index=[value for value, _ in spec.choices].index(spec.default),
                format_func=lambda value, labels=labels: labels[value],
                horizontal=True,
                key=f"option_{choice.key}_{spec.key}",
            )
        submitted = st.form_submit_button("방 만들기", type="primary")
    if submitted:
        game_key = _game_key_for(choice, players)
        room_id = session.run_action(
            room_service.create_room, session.user_id(), game_key, title, options
        )
        if room_id is not None:
            session.enter_room(room_id)
        st.rerun()


def _player_counts(choice: LobbyChoice) -> tuple[int, ...] | None:
    """인원마다 규칙이 다른 게임이면 고를 수 있는 인원. 오목처럼 하나면 None."""
    if len(choice.game_keys) == 1:
        return None
    return tuple(get_rules(key).max_players for key in choice.game_keys)


def _game_key_for(choice: LobbyChoice, players: int | None) -> str:
    if players is None:
        return choice.game_keys[0]
    return next(key for key in choice.game_keys if get_rules(key).max_players == players)


def _render_room_list(choice: LobbyChoice, interval: int | None) -> None:
    st.subheader("대기 중인 방")
    if interval is None:
        resume_button()
    else:
        st.button("새로고침", on_click=session.touch)

    rooms = room_service.list_waiting_rooms_for(choice.game_keys)
    if not rooms:
        st.caption("대기 중인 방이 없습니다. 방을 만들어 보세요.")
    for room in rooms:
        info, action = st.columns([5, 1], vertical_alignment="center")
        info.markdown(
            f"**{_room_title(choice, room)}** · 방장 {escape(room.host_nickname)} · "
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


def _room_title(choice: LobbyChoice, room: RoomSummary) -> str:
    """인원마다 다른 방은 '벽바둑 Ⅱ (3인) · 제목'처럼 구분해 보여 준다."""
    title = escape(room.title)
    if len(choice.game_keys) == 1:
        return title
    return f"{get_rules(room.game_key).display_name} · {title}"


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
