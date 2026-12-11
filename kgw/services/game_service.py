"""착수, 기권, 접속 끊김 승리 선언."""

from __future__ import annotations

import logging
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kgw.db.database import session_scope
from kgw.db.models import GameMove, GameRoom, RoomPlayer, RoomStatus
from kgw.errors import GameError
from kgw.games.base import Move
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
        room.state = result.state
        room.current_seat = result.next_seat
        room.version += 1
        if result.finished:
            _finish(room, result.winner_seat, result.reason)
        room_service.touch_presence(session, room_id, user_id)
    logger.info("착수: room_id=%d, %.0fms", room_id, (time.perf_counter() - started) * 1000)


def resign(user_id: int, room_id: int) -> None:
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        _finish(room, _opponent_seat(seat), REASON_RESIGN)
        room.version += 1


def claim_win(user_id: int, room_id: int) -> None:
    """상대의 접속 끊김이 오래 지속되면 승리로 끝낸다."""
    with session_scope() as session:
        room, seat = _lock_playing_room(session, room_id, user_id)
        # 나도 끊겼다가 방금 돌아온 경우 present_since를 먼저 초기화한다
        room_service.touch_presence(session, room_id, user_id)
        if room_service.read_poll(session, room_id, user_id).seconds_until_claim > 0:
            raise GameError("아직 승리를 선언할 수 없습니다.")
        _finish(room, seat, REASON_OPPONENT_LEFT)
        room.version += 1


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
