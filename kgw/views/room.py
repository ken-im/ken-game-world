"""방 화면: 대기실, 대국, 결과.

화면 전체를 자동 갱신되는 fragment 하나로 그린다. 매번 DB에서 version만 확인하고,
바뀌었을 때만 방의 전체 상태를 다시 읽는다.
"""

from __future__ import annotations

from functools import partial
from math import ceil

import streamlit as st

from kgw.db.models import RoomStatus
from kgw.errors import GameError
from kgw.games.base import Move
from kgw.games.registry import get_rules, load_view
from kgw.services import game_service, room_service
from kgw.services.room_service import RoomPoll, RoomSnapshot
from kgw.views import polling, session
from kgw.views.common import auto_refresh, escape, resume_button

_COMMON_REASONS = {
    game_service.REASON_RESIGN: "기권",
    game_service.REASON_OPPONENT_LEFT: "상대 접속 끊김",
}


def render(room_id: int) -> None:
    loaded = _load(room_id)
    if loaded is None:
        session.leave_room()
        session.flash("방이 닫혔습니다.")
        st.rerun()
    snapshot, _ = loaded
    interval = polling.interval_for(snapshot.status, session.idle_seconds())
    auto_refresh(_render_room, interval)(room_id, interval)


def _render_room(room_id: int, interval: int | None) -> None:
    """자동 갱신되는 fragment. 화면을 바꿔야 하면 st.rerun()으로 앱 전체를 다시 실행한다."""
    loaded = _load(room_id) if session.room_id() == room_id else None
    if loaded is None:
        st.rerun()
    snapshot, poll = loaded
    if snapshot.rematch_room_id is not None:
        session.enter_room(snapshot.rematch_room_id)
        st.rerun()
    if polling.interval_for(snapshot.status, session.idle_seconds()) != interval:
        st.rerun()

    session.show_flash()
    st.subheader(f"{get_rules(snapshot.game_key).display_name} · {escape(snapshot.title)}")
    if interval is None:
        resume_button()
    if snapshot.status == RoomStatus.WAITING:
        _render_waiting(room_id)
        return

    my_seat = snapshot.seat_of(session.user_id())
    assert my_seat is not None
    _render_players(snapshot)
    if snapshot.status == RoomStatus.PLAYING:
        _render_turn(snapshot, my_seat, poll)
    else:
        _render_result(snapshot, my_seat)
        _render_rematch(snapshot)
    load_view(snapshot.game_key).render(snapshot, my_seat, partial(_make_move, room_id))
    if snapshot.status == RoomStatus.PLAYING:
        _render_resign(room_id)


def _load(room_id: int) -> tuple[RoomSnapshot, RoomPoll] | None:
    """방의 상태를 읽는다. 방이 없거나 닫혔거나 내가 참가자가 아니면 None."""
    me = session.user_id()
    try:
        poll = room_service.poll(room_id, me, session.should_write_presence())
    except GameError:
        return None
    snapshot = session.cached_snapshot()
    # 결과 화면은 재대국 요청이 시간에 따라 만료되므로 매번 다시 읽는다
    if (
        snapshot is None
        or snapshot.version != poll.version
        or snapshot.status == RoomStatus.FINISHED
    ):
        snapshot = room_service.get_snapshot(room_id)
        if snapshot is None:
            return None
        session.cache_snapshot(snapshot)
    if snapshot.status == RoomStatus.ABORTED or snapshot.seat_of(me) is None:
        return None
    return snapshot, poll


# --- 화면 요소 ------------------------------------------------------------------------


def _render_waiting(room_id: int) -> None:
    st.info("상대가 들어오기를 기다리고 있습니다.")
    st.button("방 나가기", on_click=_leave_waiting_room, args=(room_id,))


def _render_players(snapshot: RoomSnapshot) -> None:
    labels = get_rules(snapshot.game_key).seat_labels
    parts = []
    for player in snapshot.players:
        text = f"{labels[player.seat]} {escape(player.display_name)}"
        if player.user_id == session.user_id():
            text += " (나)"
        parts.append(f"**{text} ◀**" if player.seat == snapshot.current_seat else text)
    st.markdown(f"{' vs '.join(parts)} · {snapshot.move_count}수")


def _render_turn(snapshot: RoomSnapshot, my_seat: int, poll: RoomPoll) -> None:
    if snapshot.current_seat == my_seat:
        st.success("내 차례입니다.")
    else:
        st.info("상대 차례입니다.")
    if not poll.opponent_disconnected:
        return
    if poll.seconds_until_claim > 0:
        minutes = ceil(poll.seconds_until_claim / 60)
        st.warning(
            f"상대 접속 끊김 · 약 {minutes}분 뒤에도 돌아오지 않으면 승리를 선언할 수 있습니다."
        )
        return
    st.warning("상대 접속 끊김 · 승리를 선언할 수 있습니다.")
    st.button(
        "승리 선언",
        type="primary",
        on_click=session.run_action,
        args=(game_service.claim_win, session.user_id(), snapshot.room_id),
    )


def _render_result(snapshot: RoomSnapshot, my_seat: int) -> None:
    rules = get_rules(snapshot.game_key)
    code = snapshot.result_reason or ""
    reason = _COMMON_REASONS.get(code) or rules.describe_reason(code)
    if snapshot.winner_seat is None:
        st.info(f"무승부 ({reason})")
        return
    text = f"{rules.seat_labels[snapshot.winner_seat]} 승리 ({reason})"
    if snapshot.winner_seat == my_seat:
        st.success(f"{text} — 이겼습니다! 🎉")
    else:
        st.error(f"{text} — 졌습니다.")


def _render_rematch(snapshot: RoomSnapshot) -> None:
    me = session.user_id()
    i_requested = any(p.rematch_requested for p in snapshot.players if p.user_id == me)
    opponent_requested = any(p.rematch_requested for p in snapshot.players if p.user_id != me)
    if opponent_requested:
        st.info("상대가 재대국을 요청했습니다.")
    elif i_requested:
        st.info("재대국을 요청했습니다. 상대의 수락을 기다리고 있습니다.")

    with st.container(horizontal=True):
        if not i_requested:
            st.button(
                "재대국 수락" if opponent_requested else "재대국 요청",
                type="primary",
                on_click=session.run_action,
                args=(room_service.request_rematch, me, snapshot.room_id),
            )
        st.button("로비로", on_click=_back_to_lobby, args=(snapshot.room_id,))


def _render_resign(room_id: int) -> None:
    if not session.confirming_resign():
        st.button("기권", on_click=session.set_confirming_resign, args=(True,))
        return
    st.warning("정말 기권할까요?")
    with st.container(horizontal=True):
        st.button("기권하기", type="primary", on_click=_resign, args=(room_id,))
        st.button("취소", on_click=session.set_confirming_resign, args=(False,))


# --- 버튼 동작 ------------------------------------------------------------------------


def _make_move(room_id: int, move: Move, seen_version: int) -> None:
    session.run_action(game_service.make_move, session.user_id(), room_id, move, seen_version)


def _resign(room_id: int) -> None:
    session.set_confirming_resign(False)
    session.run_action(game_service.resign, session.user_id(), room_id)


def _leave_waiting_room(room_id: int) -> None:
    # 방이 닫히면 render()가 로비로 보낸다
    session.run_action(room_service.leave_waiting_room, session.user_id(), room_id)


def _back_to_lobby(room_id: int) -> None:
    session.run_action(room_service.cancel_rematch, session.user_id(), room_id)
    session.leave_room()
