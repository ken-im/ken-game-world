"""방 화면: 대기실, 대국, 결과.

화면 전체를 자동 갱신되는 fragment 하나로 그린다. 매번 DB에서 version만 확인하고,
바뀌었을 때만 방의 전체 상태를 다시 읽는다.

V1_3인 이상 게임 지원: 대기 인원 표시, 누구 차례인지 표시, 빠진 플레이어 표시·기권 숨김,
접속 끊긴 플레이어 빼기 (2인 게임 화면은 기존과 같음)
V2_차례 시간이 지나면 자동 진행 요청
V3_무르기 요청·수락·거절. 시간 초과 기권은 게임 규칙에 따라 timeout_move가 처리한다
V4_동시 행동 단계의 진행 문구, 게임별 진행 표시(HIT/STAY는 'N라운드')
"""

from __future__ import annotations

import time
from functools import partial
from math import ceil

import streamlit as st

from kgw import config
from kgw.db.models import RoomStatus
from kgw.errors import GameError
from kgw.games.base import (
    Move,
    out_seats,
    progress_text,
    simultaneous_seats,
    supports_elimination,
    supports_undo,
)
from kgw.games.registry import get_rules, load_view
from kgw.services import game_service, room_service
from kgw.services.room_service import RoomPoll, RoomSnapshot
from kgw.views import polling, session
from kgw.views.common import auto_refresh, escape, resume_button

_COMMON_REASONS = {
    game_service.REASON_RESIGN: "기권",
    game_service.REASON_TIMEOUT: "시간 초과",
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
        _render_waiting(snapshot)
        return

    my_seat = snapshot.seat_of(session.user_id())
    assert my_seat is not None
    if snapshot.status == RoomStatus.PLAYING and _timed_out(snapshot):
        try:
            moved = game_service.timeout_move(session.user_id(), room_id)
        except GameError:
            moved = False
        if moved:
            st.rerun()
    _render_players(snapshot)
    if snapshot.status == RoomStatus.PLAYING:
        _render_turn(snapshot, my_seat, poll)
    else:
        _render_result(snapshot, my_seat)
        _render_rematch(snapshot)
    load_view(snapshot.game_key).render(snapshot, my_seat, partial(_make_move, room_id))
    if snapshot.status == RoomStatus.PLAYING and not _is_out(snapshot, my_seat):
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


def _render_waiting(snapshot: RoomSnapshot) -> None:
    total = get_rules(snapshot.game_key).max_players
    if total > 2:
        st.info(
            f"다른 플레이어를 기다리고 있습니다 ({len(snapshot.players)}/{total}명). "
            "모두 들어오면 시작합니다."
        )
    else:
        st.info("상대가 들어오기를 기다리고 있습니다.")
    st.button("방 나가기", on_click=_leave_waiting_room, args=(snapshot.room_id,))


def _render_players(snapshot: RoomSnapshot) -> None:
    rules = get_rules(snapshot.game_key)
    labels = rules.seat_labels
    gone = out_seats(rules, snapshot.state)
    parts = []
    for player in snapshot.players:
        text = f"{labels[player.seat]} {escape(player.display_name)}"
        if player.user_id == session.user_id():
            text += " (나)"
        if player.seat in gone:
            text = f"~~{text}~~ (빠짐)"
        parts.append(f"**{text} ◀**" if player.seat == snapshot.current_seat else text)
    progress = progress_text(rules, snapshot.state, snapshot.move_count)
    st.markdown(f"{' vs '.join(parts)} · {progress}")


def _render_turn(snapshot: RoomSnapshot, my_seat: int, poll: RoomPoll) -> None:
    if supports_elimination(get_rules(snapshot.game_key)):
        _render_turn_multi(snapshot, my_seat, poll)
        return
    if not _render_simultaneous(snapshot, my_seat) and not _render_undo(snapshot, my_seat):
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


def _render_turn_multi(snapshot: RoomSnapshot, my_seat: int, poll: RoomPoll) -> None:
    """3인 이상 게임: 누구 차례인지, 접속이 끊긴 플레이어를 뺄 수 있는지."""
    rules = get_rules(snapshot.game_key)
    if _is_out(snapshot, my_seat):
        st.info("게임에서 빠졌습니다. 남은 플레이어들이 끝낼 때까지 지켜볼 수 있습니다.")
        st.button("로비로", on_click=session.leave_room)
        return
    if not _render_simultaneous(snapshot, my_seat):
        if snapshot.current_seat == my_seat:
            st.success("내 차례입니다.")
        else:
            current = next((p for p in snapshot.players if p.seat == snapshot.current_seat), None)
            name = escape(current.display_name) if current else ""
            label = rules.seat_labels[snapshot.current_seat] if current else ""
            st.info(f"{label} {name} 차례입니다.")

    gone = set(out_seats(rules, snapshot.state))
    me = session.user_id()
    away = [
        p
        for p in snapshot.players
        if p.user_id != me
        and p.seat not in gone
        and poll.away_seconds.get(p.user_id, 0.0) >= config.PRESENCE_TIMEOUT_SECONDS
    ]
    if not away:
        return
    names = ", ".join(escape(p.display_name) for p in away)
    seats_by_user = {p.user_id: p.seat for p in snapshot.players}
    claimable = game_service.claimable_seats(
        snapshot.state, snapshot.game_key, me, poll, seats_by_user
    )
    if not claimable:
        st.warning(
            f"{names} 접속 끊김 · 약 {ceil(config.CLAIM_WIN_SECONDS / 60)}분 동안 돌아오지 않으면 "
            "게임에서 뺄 수 있습니다."
        )
        return
    st.warning(f"{names} 접속 끊김 · 게임에서 빼고 나머지끼리 계속할 수 있습니다.")
    st.button(
        "끊긴 플레이어 빼기",
        type="primary",
        on_click=session.run_action,
        args=(game_service.claim_win, me, snapshot.room_id),
    )


def _render_simultaneous(snapshot: RoomSnapshot, my_seat: int) -> bool:
    """모두 한꺼번에 고르는 단계면 진행 상황을 그리고 True를 반환한다."""
    rules = get_rules(snapshot.game_key)
    waiting = simultaneous_seats(rules, snapshot.state)
    if not waiting:
        return False
    total = len(snapshot.players) - len(out_seats(rules, snapshot.state))
    if my_seat in waiting:
        st.success("모두 함께 고르는 차례입니다. 내 선택을 기다리고 있습니다.")
    else:
        st.info(f"다른 플레이어가 고르는 중입니다 ({total - len(waiting)}/{total}명 완료).")
    return True


def _render_undo(snapshot: RoomSnapshot, my_seat: int) -> bool:
    """무르기 요청을 그린다. 그렸으면 True이고, 그때는 차례 문구를 따로 그리지 않는다."""
    if not supports_undo(get_rules(snapshot.game_key)):
        return False
    request = snapshot.state.get("undo_request")
    if isinstance(request, dict) and request.get("seat") == my_seat:
        st.info("무르기를 요청했습니다. 상대의 수락을 기다리고 있습니다.")
        st.button("요청 취소", on_click=_resolve_undo, args=(snapshot.room_id, False))
        return True
    if isinstance(request, dict):
        st.warning("상대가 무르기를 요청했습니다. 수락하거나 거절해 주세요.")
        with st.container(horizontal=True):
            st.button(
                "수락",
                type="primary",
                on_click=_resolve_undo,
                args=(snapshot.room_id, True),
            )
            st.button("거절", on_click=_resolve_undo, args=(snapshot.room_id, False))
        return True
    if snapshot.current_seat != my_seat and snapshot.move_count > 0:
        st.info("상대 차례입니다.")
        st.button("무르기 요청", on_click=_request_undo, args=(snapshot.room_id,))
        return True
    return False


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
    elif supports_elimination(rules):
        st.info(f"{text} — 전체 순위는 아래에서 볼 수 있습니다.")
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


def _timed_out(snapshot: RoomSnapshot) -> bool:
    deadline = (snapshot.state or {}).get("turn_deadline")
    return bool(deadline) and time.time() >= deadline + game_service.TIMEOUT_GRACE_SECONDS


def _is_out(snapshot: RoomSnapshot, seat: int) -> bool:
    return seat in out_seats(get_rules(snapshot.game_key), snapshot.state)


# --- 버튼 동작 ------------------------------------------------------------------------


def _make_move(room_id: int, move: Move, seen_version: int) -> None:
    session.run_action(game_service.make_move, session.user_id(), room_id, move, seen_version)


def _request_undo(room_id: int) -> None:
    session.run_action(game_service.request_undo, session.user_id(), room_id)


def _resolve_undo(room_id: int, accept: bool) -> None:
    session.run_action(game_service.resolve_undo, session.user_id(), room_id, accept)


def _resign(room_id: int) -> None:
    session.set_confirming_resign(False)
    session.run_action(game_service.resign, session.user_id(), room_id)


def _leave_waiting_room(room_id: int) -> None:
    # 방이 닫히면 render()가 로비로 보낸다
    session.run_action(room_service.leave_waiting_room, session.user_id(), room_id)


def _back_to_lobby(room_id: int) -> None:
    session.run_action(room_service.cancel_rematch, session.user_id(), room_id)
    session.leave_room()
