"""착수, 기권, 접속 끊김 승리 선언.

V1_3인 이상 게임 지원: 기권·접속 끊김 시 그 플레이어만 빠지고 나머지끼리 계속 (2인 게임은 기존과 같음)
V2_차례 시간 제한: 마감 시각 갱신, 시간 초과 시 게임 규칙의 자동 수로 대신 두기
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
from kgw.games.base import Move, State, out_seats, supports_elimination
from kgw.games.registry import get_rules
from kgw.services import room_service

logger = logging.getLogger(__name__)

REASON_RESIGN = "RESIGN"
REASON_OPPONENT_LEFT = "OPPONENT_LEFT"


def make_move(user_id: int, room_id: int, move: Move, seen_version: int) -> None:
    """착수한다. `seen_version`은 사용자가 클릭할 때 보고 있던 방의 version이다."""
    started = time.perf_counter()
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        if room.version != seen_version:
            raise GameError("상대가 먼저 두어 화면을 갱신했습니다.")
        if room.current_seat != seat:
            raise GameError("상대 차례입니다.")
        rules = get_rules(room.game_key)
        error = rules.validate_move(room.state, seat, move)
        if error is not None:
            raise GameError(error)

        result = rules.apply_move(room.state, seat, move)
        last_no = session.scalar(
            select(func.max(GameMove.move_no)).where(GameMove.room_id == room_id)
        )
        session.add(GameMove(room_id=room_id, move_no=(last_no or 0) + 1, seat=seat, payload=move))
        room.current_seat = result.next_seat
        room.state = room_service.stamp_deadline(result.state, result.next_seat)
        room.version += 1
        if result.finished:
            _finish(room, result.winner_seat, result.reason)
        room_service.touch_presence(session, room_id, user_id)
    logger.info("착수: room_id=%d, %.0fms", room_id, (time.perf_counter() - started) * 1000)


TIMEOUT_GRACE_SECONDS = 1.0  # 화면 시계 차이를 감안한 여유


def timeout_move(user_id: int, room_id: int) -> bool:
    """차례 시간이 지났으면 그 차례 플레이어 대신 자동으로 둔다. 참가자 누구나 부를 수 있다.

    여러 화면이 동시에 불러도 한 번만 두어진다. 아직 시간이 남았거나 이미 처리됐으면 False.
    """
    with session_scope() as session:
        room, my_seat = _lock_playing_room(session, room_id, user_id)
        rules = get_rules(room.game_key)
        deadline = (room.state or {}).get("turn_deadline")
        if not deadline or time.time() < deadline + TIMEOUT_GRACE_SECONDS:
            return False
        if my_seat in out_seats(rules, room.state) or room.current_seat is None:
            return False
        if not hasattr(rules, "auto_move"):
            return False
        seat = room.current_seat
        move = rules.auto_move(room.state, seat)  # type: ignore[attr-defined]
        error = rules.validate_move(room.state, seat, move)
        if error is not None:
            logger.error("자동 수가 규칙에 맞지 않음: room_id=%d, %s, %s", room_id, move, error)
            return False
        result = rules.apply_move(room.state, seat, move)
        last_no = session.scalar(
            select(func.max(GameMove.move_no)).where(GameMove.room_id == room_id)
        )
        session.add(GameMove(room_id=room_id, move_no=(last_no or 0) + 1, seat=seat, payload=move))
        room.current_seat = result.next_seat
        state = dict(result.state)
        if isinstance(state.get("last"), dict):
            state["last"] = {**state["last"], "auto": True}
        room.state = room_service.stamp_deadline(state, result.next_seat)
        room.version += 1
        if result.finished:
            _finish(room, result.winner_seat, result.reason)
    logger.info("시간 초과 자동 진행: room_id=%d, seat=%d", room_id, seat)
    return True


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
    room.state = state if same_turn else room_service.stamp_deadline(state, result.next_seat)
    if result.finished:
        _finish(room, result.winner_seat, result.reason)
    logger.info("플레이어 빠짐: room_id=%d, seat=%d, 사유=%s", room.room_id, seat, reason)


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
