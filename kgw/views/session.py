"""브라우저 세션에 저장하는 값: 로그인 정보, 현재 방, 알림, 마지막 조작 시각."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import streamlit as st
from sqlalchemy.exc import OperationalError

from kgw import config
from kgw.errors import GameError
from kgw.services.auth import UserInfo
from kgw.services.room_service import RoomSnapshot

logger = logging.getLogger(__name__)

_USER = "user"
_NICKNAME = "nickname"
_ROOM_ID = "room_id"
_FLASH = "flash"
_LAST_ACTIVITY = "last_activity"
_SNAPSHOT = "snapshot"
_PRESENCE_WRITTEN = "presence_written"
_CONFIRM_RESIGN = "confirm_resign"


# --- 로그인 ---------------------------------------------------------------------------


def user() -> UserInfo | None:
    """아이디와 비밀번호를 확인한 사용자. 별칭은 아직 입력하지 않았을 수 있다."""
    return st.session_state.get(_USER)


def user_id() -> int:
    return st.session_state[_USER].user_id


def nickname() -> str | None:
    return st.session_state.get(_NICKNAME)


def set_user(info: UserInfo) -> None:
    st.session_state[_USER] = info


def set_nickname(value: str) -> None:
    st.session_state[_NICKNAME] = value
    touch()


def logout() -> None:
    st.session_state.clear()


# --- 현재 방 --------------------------------------------------------------------------


def room_id() -> int | None:
    return st.session_state.get(_ROOM_ID)


def enter_room(value: int) -> None:
    _reset_room()
    st.session_state[_ROOM_ID] = value
    touch()


def leave_room() -> None:
    _reset_room()
    touch()


def _reset_room() -> None:
    for key in (_ROOM_ID, _SNAPSHOT, _PRESENCE_WRITTEN, _CONFIRM_RESIGN):
        st.session_state.pop(key, None)


def cached_snapshot() -> RoomSnapshot | None:
    return st.session_state.get(_SNAPSHOT)


def cache_snapshot(snapshot: RoomSnapshot) -> None:
    """방의 상태를 저장한다. 방이 바뀌었으면 조작이 있었던 것으로 보고 자동 갱신을 계속한다."""
    previous = cached_snapshot()
    if previous is None or previous.version != snapshot.version:
        touch()
    st.session_state[_SNAPSHOT] = snapshot


def should_write_presence() -> bool:
    """last_seen_at을 저장할 때가 되었으면 True. 저장 간격을 지키기 위해 시각을 기록한다."""
    now = time.monotonic()
    written = st.session_state.get(_PRESENCE_WRITTEN)
    if written is not None and now - written < config.PRESENCE_WRITE_SECONDS:
        return False
    st.session_state[_PRESENCE_WRITTEN] = now
    return True


def confirming_resign() -> bool:
    return bool(st.session_state.get(_CONFIRM_RESIGN))


def set_confirming_resign(value: bool) -> None:
    st.session_state[_CONFIRM_RESIGN] = value
    touch()


# --- 조작 시각 ------------------------------------------------------------------------


def touch() -> None:
    """사용자가 조작했음을 기록한다."""
    st.session_state[_LAST_ACTIVITY] = time.monotonic()


def idle_seconds() -> float:
    return time.monotonic() - st.session_state.get(_LAST_ACTIVITY, 0.0)


# --- 알림 -----------------------------------------------------------------------------


def flash(message: str) -> None:
    """다음에 화면을 그릴 때 한 번 보여줄 알림."""
    st.session_state[_FLASH] = message


def show_flash() -> None:
    message = st.session_state.pop(_FLASH, None)
    if message:
        st.toast(message, icon="⚠️")


def run_action[T](action: Callable[..., T], *args: Any) -> T | None:
    """버튼 콜백에서 서비스를 호출한다. 오류는 알림으로 바꾸고 None을 반환한다."""
    touch()
    try:
        return action(*args)
    except GameError as error:
        flash(str(error))
    except OperationalError:
        logger.exception("버튼 처리 중 DB 오류")
        flash("서버에 연결하지 못했습니다. 다시 시도해 주세요.")
    return None
