"""착수, 기권, 접속 끊김 승리 선언.

V1_3인 이상 게임 지원: 기권·접속 끊김 시 그 플레이어만 빠지고 나머지끼리 계속 (2인 게임은 기존과 같음)
V2_차례 시간 제한: 마감 시각 갱신, 시간 초과 시 게임 규칙의 자동 수로 대신 두기
V3_무르기(요청 후 상대 수락)와, 자동 수가 없는 게임의 시간 초과 기권
V4_동시 행동 단계: 차례·version 검사 없이 고르지 않은 좌석 누구나 두고, 시간 초과 시 모두 자동으로 고른다
"""

from __future__ import annotations

import logging
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kgw import config
from kgw.db.database import session_scope
from kgw.db.models import GameMove, GameRoom, RoomPlayer, RoomStatus
from kgw.errors import GameError
from kgw.games.base import (
    GameRules,
    Move,
    State,
    initial_state_for,
    out_seats,
    resigns_on_timeout,
    simultaneous_seats,
    supports_elimination,
    supports_undo,
)
from kgw.games.registry import get_rules
from kgw.services import room_service

logger = logging.getLogger(__name__)

REASON_RESIGN = "RESIGN"
REASON_TIMEOUT = "TIMEOUT"
REASON_OPPONENT_LEFT = "OPPONENT_LEFT"


def make_move(user_id: int, room_id: int, move: Move, seen_version: int) -> None:
    """착수한다. `seen_version`은 사용자가 클릭할 때 보고 있던 방의 version이다."""
    started = time.perf_counter()
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        rules = get_rules(room.game_key)
        # 동시 행동 중에는 다른 사람이 먼저 골라도 내 선택과 겹치지 않으므로 version을 보지 않는다
        simultaneous = bool(simultaneous_seats(rules, room.state))
        if not simultaneous and room.version != seen_version:
            raise GameError("상대가 먼저 두어 화면을 갱신했습니다.")
        pending = (room.state or {}).get("undo_request")
        if isinstance(pending, dict):
            if pending.get("seat") == seat:
                raise GameError("무르기 요청 중입니다. 취소하거나 상대의 수락을 기다려 주세요.")
            raise GameError("무르기 요청에 먼저 답해 주세요.")
        if not simultaneous and room.current_seat != seat:
            raise GameError("상대 차례입니다.")
        error = rules.validate_move(room.state, seat, move)
        if error is not None:
            raise GameError(error)

        result = rules.apply_move(room.state, seat, move)
        last_no = session.scalar(
            select(func.max(GameMove.move_no)).where(GameMove.room_id == room_id)
        )
        session.add(GameMove(room_id=room_id, move_no=(last_no or 0) + 1, seat=seat, payload=move))
        room.current_seat = result.next_seat
        room.state = _stamp(rules, result.state, result.next_seat, was_simultaneous=simultaneous)
        room.version += 1
        if result.finished:
            _finish(room, result.winner_seat, result.reason)
        room_service.touch_presence(session, room_id, user_id)
    logger.info("착수: room_id=%d, %.0fms", room_id, (time.perf_counter() - started) * 1000)


TIMEOUT_GRACE_SECONDS = 1.0  # 화면 시계 차이를 감안한 여유


def timeout_move(user_id: int, room_id: int) -> bool:
    """차례 시간이 지났으면 처리한다. 참가자 누구나 부를 수 있다.

    자동 수(`auto_move`)가 있는 게임은 그 수로 대신 둔다.
    시간 초과를 기권으로 처리하는 게임은 그 차례 플레이어의 패로 끝낸다.
    여러 화면이 동시에 불러도 한 번만 처리된다. 아직 시간이 남았거나 이미 처리됐으면 False.
    """
    with session_scope() as session:
        room, my_seat = _lock_playing_room(session, room_id, user_id)
        rules = get_rules(room.game_key)
        state = room.state or {}
        deadline = state.get("turn_deadline")
        if not deadline or time.time() < deadline + TIMEOUT_GRACE_SECONDS:
            return False
        if state.get("undo_request"):
            return False
        waiting = simultaneous_seats(rules, room.state)
        if my_seat in out_seats(rules, room.state) or (room.current_seat is None and not waiting):
            return False
        seats = waiting or [room.current_seat]
        seat = seats[0]
        if hasattr(rules, "auto_move"):
            last_no = session.scalar(
                select(func.max(GameMove.move_no)).where(GameMove.room_id == room_id)
            )
            new_state = room.state
            for move_no, seat in enumerate(seats, start=(last_no or 0) + 1):
                move = rules.auto_move(new_state, seat)  # type: ignore[attr-defined]
                error = rules.validate_move(new_state, seat, move)
                if error is not None:
                    logger.error(
                        "자동 수가 규칙에 맞지 않음: room_id=%d, %s, %s", room_id, move, error
                    )
                    return False
                result = rules.apply_move(new_state, seat, move)
                session.add(GameMove(room_id=room_id, move_no=move_no, seat=seat, payload=move))
                new_state = dict(result.state)
                if result.finished:
                    break
            room.current_seat = result.next_seat
            if isinstance(new_state.get("last"), dict):
                new_state["last"] = {**new_state["last"], "auto": True}
            room.state = _stamp(rules, new_state, result.next_seat)
            room.version += 1
            if result.finished:
                _finish(room, result.winner_seat, result.reason)
            how = "자동 진행"
        elif resigns_on_timeout(rules):
            if supports_elimination(rules):
                _eliminate(room, seat, REASON_TIMEOUT)
            else:
                _finish(room, _opponent_seat(seat), REASON_TIMEOUT)
            room.version += 1
            how = "기권"
        else:
            return False
    logger.info("시간 초과 %s: room_id=%d, seat=%d", how, room_id, seat)
    return True


def request_undo(user_id: int, room_id: int) -> None:
    """내가 둔 마지막 수를 무르고 싶다고 상대에게 알린다.

    상대가 답할 때까지 차례 시계는 멈춘다. 같은 요청을 다시 해도 시계를 새로 멈추지 않는다.
    """
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        _ensure_undo_game(room)
        state = dict(room.state or {})
        pending = state.get("undo_request")
        if isinstance(pending, dict) and pending.get("seat") == seat:
            return
        if pending:
            raise GameError("상대의 무르기 요청이 있습니다.")
        last = _last_move(session, room.room_id)
        if last is None:
            raise GameError("무를 수가 없습니다.")
        if last.seat != seat:
            raise GameError("내가 둔 수만 무를 수 있습니다.")
        deadline = state.get("turn_deadline")
        timed = type(deadline) in (int, float)
        if timed and time.time() >= deadline + TIMEOUT_GRACE_SECONDS:
            raise GameError("착수 시간이 이미 지났습니다.")
        remaining = max(0.0, float(deadline) - time.time()) if timed else None
        room.state = {
            **state,
            "undo_request": {"seat": seat, "remaining": remaining},
            "turn_deadline": None,
        }
        room.version += 1
        room_service.touch_presence(session, room_id, user_id)
    logger.info("무르기 요청: room_id=%d, seat=%d", room_id, seat)


def resolve_undo(user_id: int, room_id: int, accept: bool) -> None:
    """무르기 요청을 처리한다. 요청한 사람은 취소만 할 수 있고, 상대는 수락하거나 거절한다."""
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        _ensure_undo_game(room)
        state = dict(room.state or {})
        pending = state.get("undo_request")
        if not isinstance(pending, dict) or type(pending.get("seat")) is not int:
            raise GameError("무르기 요청이 없습니다.")
        if pending["seat"] == seat:
            if accept:
                raise GameError("상대의 수락을 기다려 주세요.")
            _resume_clock(room, state)
            action = "취소"
        elif accept:
            _undo_last_move(session, room)
            action = "수락"
        else:
            _resume_clock(room, state)
            action = "거절"
        room.version += 1
        room_service.touch_presence(session, room_id, user_id)
    logger.info("무르기 %s: room_id=%d, seat=%d", action, room_id, seat)


def resign(user_id: int, room_id: int) -> None:
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        rules = get_rules(room.game_key)
        if supports_elimination(rules):
            if seat in out_seats(rules, room.state):
                raise GameError("이미 빠진 플레이어입니다.")
            _eliminate(room, seat, REASON_RESIGN)
        else:
            _finish(room, _opponent_seat(seat), REASON_RESIGN)
        room.version += 1


def claim_win(user_id: int, room_id: int) -> None:
    """상대의 접속 끊김이 오래 지속되면 승리로 끝낸다."""
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        # 나도 끊겼다가 방금 돌아온 경우 present_since를 먼저 초기화한다
        room_service.touch_presence(session, room_id, user_id)
        poll = room_service.read_poll(session, room_id, user_id)
        rules = get_rules(room.game_key)
        if supports_elimination(rules):
            _remove_disconnected(session, room, seat, poll)
        else:
            if poll.seconds_until_claim > 0:
                raise GameError("아직 승리를 선언할 수 없습니다.")
            _finish(room, seat, REASON_OPPONENT_LEFT)
        room.version += 1


def claimable_seats(
    state: State,
    game_key: str,
    me: int,
    poll: room_service.RoomPoll,
    seats_by_user: dict[int, int],
) -> list[int]:
    """3인 이상 게임에서 접속이 오래 끊겨 빼낼 수 있는 좌석들. `me`는 내 user_id."""
    rules = get_rules(game_key)
    gone = set(out_seats(rules, state))
    my_present = poll.my_present_seconds
    return sorted(
        seat
        for user_id, seat in seats_by_user.items()
        if user_id != me
        and seat not in gone
        and min(poll.away_seconds.get(user_id, 0.0), my_present) >= config.CLAIM_WIN_SECONDS
    )


def _remove_disconnected(
    session: Session, room: GameRoom, my_seat: int, poll: room_service.RoomPoll
) -> None:
    seats_by_user = dict(
        session.execute(
            select(RoomPlayer.user_id, RoomPlayer.seat).where(RoomPlayer.room_id == room.room_id)
        ).all()
    )
    me = next(uid for uid, seat in seats_by_user.items() if seat == my_seat)
    targets = claimable_seats(room.state, room.game_key, me, poll, seats_by_user)
    if not targets:
        raise GameError("아직 빼낼 수 있는 플레이어가 없습니다.")
    for seat in targets:
        if room.status != RoomStatus.PLAYING:
            break
        _eliminate(room, seat, REASON_OPPONENT_LEFT)


def _eliminate(room: GameRoom, seat: int, reason: str) -> None:
    """3인 이상 게임에서 한 명을 뺀다. 한 명만 남으면 게임 규칙의 판정으로 끝난다."""
    rules = get_rules(room.game_key)
    result = rules.eliminate(room.state, seat, room.current_seat)  # type: ignore[attr-defined]
    state = dict(result.state)
    if isinstance(state.get("last"), dict):
        state["last"] = {**state["last"], "why": reason}
    same_turn = result.next_seat == room.current_seat
    room.current_seat = result.next_seat
    # 차례가 그대로면 남은 시간도 그대로 둔다
    room.state = state if same_turn else _stamp(rules, state, result.next_seat)
    if result.finished:
        _finish(room, result.winner_seat, result.reason)
    logger.info("플레이어 빠짐: room_id=%d, seat=%d, 사유=%s", room.room_id, seat, reason)


def _stamp(
    rules: GameRules, state: State, next_seat: int | None, was_simultaneous: bool = False
) -> State:
    """다음 차례의 마감 시각을 적는다. 동시 행동이 이어지는 중이면 원래 마감을 그대로 둔다."""
    simultaneous = bool(simultaneous_seats(rules, state))
    if was_simultaneous and simultaneous:
        return state
    return room_service.stamp_deadline(state, next_seat, simultaneous=simultaneous)


def _ensure_undo_game(room: GameRoom) -> None:
    if not supports_undo(get_rules(room.game_key)):
        raise GameError("이 게임은 무르기를 지원하지 않습니다.")


def _last_move(session: Session, room_id: int) -> GameMove | None:
    return session.scalar(
        select(GameMove)
        .where(GameMove.room_id == room_id)
        .order_by(GameMove.move_no.desc())
        .limit(1)
    )


def _resume_clock(room: GameRoom, state: State) -> None:
    """무르기 요청을 치우고, 멈추기 전에 남아 있던 시간으로 차례 시계를 다시 켠다."""
    pending = state.get("undo_request")
    remaining = pending.get("remaining") if isinstance(pending, dict) else None
    restored: State = {key: value for key, value in state.items() if key != "undo_request"}
    if room.current_seat is not None and type(remaining) in (int, float):
        room.state = {**restored, "turn_deadline": time.time() + float(remaining)}
        return
    room.state = room_service.stamp_deadline(restored, room.current_seat)


def _undo_last_move(session: Session, room: GameRoom) -> None:
    """마지막 착수를 지우고, 그 직전까지의 수를 다시 놓아 그 사람의 차례로 되돌린다."""
    rules = get_rules(room.game_key)
    moves = list(
        session.scalars(
            select(GameMove).where(GameMove.room_id == room.room_id).order_by(GameMove.move_no)
        ).all()
    )
    if not moves:
        raise GameError("무를 수가 없습니다.")
    session.delete(moves[-1])
    stored = (room.state or {}).get("options")
    state = initial_state_for(rules, stored) if isinstance(stored, dict) else rules.initial_state()
    first = state.get("first_seat", 0)
    next_seat = first if type(first) is int else 0
    for move in moves[:-1]:
        result = rules.apply_move(state, move.seat, move.payload)
        if result.finished or result.next_seat is None:
            raise GameError("무르기에 실패했습니다.")
        state = result.state
        next_seat = result.next_seat
    state.pop("undo_request", None)
    room.current_seat = next_seat
    room.state = room_service.stamp_deadline(state, next_seat)


def _lock_playing_room(session: Session, room_id: int, user_id: int) -> tuple[GameRoom, int]:
    """진행 중인 방을 잠그고 (방, 내 좌석)을 반환한다."""
    room = room_service.lock_room(session, room_id)
    if room.status != RoomStatus.PLAYING:
        raise GameError("진행 중인 대국이 아닙니다.")
    seat = session.scalar(
        select(RoomPlayer.seat).where(RoomPlayer.room_id == room_id, RoomPlayer.user_id == user_id)
    )
    if seat is None:
        raise GameError("이 대국의 참가자가 아닙니다.")
    return room, seat


def _opponent_seat(seat: int) -> int:
    return 1 - seat  # 현재는 2인 게임만 있다


def _finish(room: GameRoom, winner_seat: int | None, reason: str | None) -> None:
    room.status = RoomStatus.FINISHED
    room.current_seat = None
    room.winner_seat = winner_seat
    room.result_reason = reason
    room.finished_at = func.now()
