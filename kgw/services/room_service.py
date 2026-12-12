"""방 만들기, 입장, 나가기, 조회, 재대국.

잠금 순서는 항상 사용자(app_user) → 방(game_room)이다. 사용자가 여럿이면 user_id가
작은 쪽부터 잠근다. 방이 바뀔 때마다 version을 1 올려 상대 화면이 변화를 알아채게 한다.

V1_RoomPoll에 플레이어별 응답 없는 시간(away_seconds) 추가 (3인 이상 게임의 접속 끊김 처리용)
V2_방 옵션(시간 제한·선 추첨 등) 저장과 재대국 때 이어받기, 차례 마감 시각 기록
V3_동시 행동으로 시작하는 게임(HIT/STAY)은 차례 좌석 없이 시작하고 마감 시각을 적는다
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, case, func, or_, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from kgw import config
from kgw.db.database import session_scope
from kgw.db.models import ACTIVE_STATUSES, AppUser, GameMove, GameRoom, RoomPlayer, RoomStatus
from kgw.errors import GameError
from kgw.games.base import (
    State,
    first_turn,
    initial_state_for,
    normalize_options,
    simultaneous_seats,
)
from kgw.games.registry import get_rules

logger = logging.getLogger(__name__)


class ActiveRoomError(GameError):
    """이미 다른 방에 참가 중."""


@dataclass(frozen=True)
class RoomSummary:
    room_id: int
    game_key: str
    title: str
    status: str
    host_nickname: str
    created_at: datetime
    options: dict[str, object] = field(default_factory=dict)  # 방 옵션 (없으면 빈 dict)


@dataclass(frozen=True)
class PlayerInfo:
    seat: int
    user_id: int
    display_name: str  # 같은 방에서 별칭이 겹치면 별칭(아이디)
    rematch_requested: bool


@dataclass(frozen=True)
class RoomSnapshot:
    """화면을 그리는 데 필요한 방 전체 정보."""

    room_id: int
    game_key: str
    title: str
    status: str
    state: State
    current_seat: int | None
    version: int
    winner_seat: int | None
    result_reason: str | None
    rematch_room_id: int | None
    move_count: int
    players: tuple[PlayerInfo, ...]

    def seat_of(self, user_id: int) -> int | None:
        return next((p.seat for p in self.players if p.user_id == user_id), None)


@dataclass(frozen=True)
class RoomPoll:
    """자동 갱신 때 확인하는 가벼운 상태."""

    version: int
    opponent_away_seconds: float  # 상대가 마지막으로 응답한 뒤 지난 시간 (상대가 없으면 0)
    my_present_seconds: float  # 내가 끊기지 않고 접속해 있는 시간
    away_seconds: dict[int, float] = field(default_factory=dict)  # user_id별 마지막 응답 뒤 시간

    @property
    def opponent_disconnected(self) -> bool:
        return self.opponent_away_seconds >= config.PRESENCE_TIMEOUT_SECONDS

    @property
    def seconds_until_claim(self) -> float:
        """승리 선언이 가능해질 때까지 남은 시간. 0 이하면 지금 가능하다."""
        return config.CLAIM_WIN_SECONDS - min(self.opponent_away_seconds, self.my_present_seconds)


# --- 조회 -----------------------------------------------------------------------------


def list_waiting_rooms(game_key: str) -> list[RoomSummary]:
    """입장할 수 있는 방 목록. 방장이 접속해 있지 않은 방은 제외한다."""
    return list_waiting_rooms_for((game_key,))


def list_waiting_rooms_for(game_keys: tuple[str, ...]) -> list[RoomSummary]:
    """여러 종류의 대기 방을 한 목록으로 돌려준다. 최신 방이 앞에 온다."""
    if not game_keys:
        return []
    with session_scope() as session:
        rows = session.execute(
            select(GameRoom, RoomPlayer.nickname)
            .join(RoomPlayer, _is_host())
            .where(
                GameRoom.status == RoomStatus.WAITING,
                GameRoom.game_key.in_(game_keys),
                RoomPlayer.last_seen_at > _seconds_ago(config.PRESENCE_TIMEOUT_SECONDS),
            )
            .order_by(GameRoom.room_id.desc())
        ).all()
        return [_summary(room, nickname) for room, nickname in rows]


def find_active_room(user_id: int) -> RoomSummary | None:
    """내가 참가 중인 대기/진행 방."""
    with session_scope() as session:
        room = _active_room(session, user_id)
        if room is None:
            return None
        host = _player(session, room.room_id, room.created_by)
        return _summary(room, host.nickname if host else "")


def get_snapshot(room_id: int) -> RoomSnapshot | None:
    with session_scope() as session:
        room = session.get(GameRoom, room_id)
        if room is None:
            return None
        rows = session.execute(
            select(
                RoomPlayer.seat,
                RoomPlayer.user_id,
                RoomPlayer.nickname,
                AppUser.login_id,
                func.coalesce(_rematch_request_is_valid(), False),
            )
            .join(AppUser, AppUser.user_id == RoomPlayer.user_id)
            .where(RoomPlayer.room_id == room_id)
            .order_by(RoomPlayer.seat)
        ).all()
        nickname_counts = Counter(nickname for _, _, nickname, _, _ in rows)
        players = tuple(
            PlayerInfo(
                seat=seat,
                user_id=user_id,
                display_name=(
                    f"{nickname}({login_id})" if nickname_counts[nickname] > 1 else nickname
                ),
                rematch_requested=requested,
            )
            for seat, user_id, nickname, login_id, requested in rows
        )
        last_move_no = session.scalar(
            select(func.max(GameMove.move_no)).where(GameMove.room_id == room_id)
        )
        return RoomSnapshot(
            room_id=room.room_id,
            game_key=room.game_key,
            title=room.title,
            status=room.status,
            state=room.state,
            current_seat=room.current_seat,
            version=room.version,
            winner_seat=room.winner_seat,
            result_reason=room.result_reason,
            rematch_room_id=room.rematch_room_id,
            move_count=last_move_no or 0,
            players=players,
        )


def poll(room_id: int, user_id: int, record_presence: bool) -> RoomPoll:
    """방의 변화와 상대의 접속 상태를 확인한다."""
    with session_scope() as session:
        if record_presence:
            touch_presence(session, room_id, user_id)
        return read_poll(session, room_id, user_id)


# --- 방 만들기 / 입장 / 나가기 ----------------------------------------------------------


def create_room(
    user_id: int, game_key: str, title: str, options: dict[str, object] | None = None
) -> int:
    """방을 만든다. `options`는 게임이 제공하는 방 옵션 (시작할 때 게임 상태로 넘긴다)."""
    with session_scope() as session:
        user = lock_users(session, [user_id])[0]
        _ensure_no_active_room(session, user_id)
        nickname = _nickname(user)
        room = GameRoom(
            game_key=game_key,
            title=title.strip()[: config.ROOM_TITLE_MAX_LENGTH] or f"{nickname}의 방",
            status=RoomStatus.WAITING,
            created_by=user_id,
            state={"options": normalize_options(get_rules(game_key), options)},
        )
        session.add(room)
        session.flush()
        session.add(RoomPlayer(room_id=room.room_id, seat=0, user_id=user_id, nickname=nickname))
        logger.info("방 생성: room_id=%d, user_id=%d", room.room_id, user_id)
        return room.room_id


def join_room(user_id: int, room_id: int) -> int:
    """방에 입장하고 room_id를 반환한다. 정원이 차면 대국을 시작한다."""
    with session_scope() as session:
        user = lock_users(session, [user_id])[0]
        _ensure_no_active_room(session, user_id)
        room = lock_room(session, room_id)
        if room.status != RoomStatus.WAITING:
            raise GameError("이미 시작했거나 없어진 방입니다.")
        seat = session.scalar(
            select(func.count()).select_from(RoomPlayer).where(RoomPlayer.room_id == room_id)
        )
        assert seat is not None
        session.add(
            RoomPlayer(room_id=room_id, seat=seat, user_id=user_id, nickname=_nickname(user))
        )
        if seat + 1 == get_rules(room.game_key).max_players:
            _start(room)
        room.version += 1
        logger.info("방 입장: room_id=%d, user_id=%d, seat=%d", room_id, user_id, seat)
        return room_id


def leave_waiting_room(user_id: int, room_id: int) -> None:
    """방장이 대기실에서 나가면 방을 없앤다."""
    with session_scope() as session:
        room = lock_room(session, room_id)
        if room.status != RoomStatus.WAITING:
            raise GameError("대국이 이미 시작되었습니다.")
        if room.created_by != user_id:
            raise GameError("방장만 방을 닫을 수 있습니다.")
        room.status = RoomStatus.ABORTED
        room.finished_at = func.now()
        room.version += 1
        logger.info("방 닫기: room_id=%d", room_id)


# --- 재대국 ---------------------------------------------------------------------------


def request_rematch(user_id: int, room_id: int) -> None:
    """재대국을 요청한다. 상대가 이미 요청한 상태면 수락으로 처리해 새 방을 만든다."""
    with session_scope() as session:
        user_ids = session.scalars(
            select(RoomPlayer.user_id).where(RoomPlayer.room_id == room_id)
        ).all()
        if user_id not in user_ids:
            raise GameError("이 대국의 참가자가 아닙니다.")
        lock_users(session, user_ids)
        room = lock_room(session, room_id)
        if room.status != RoomStatus.FINISHED:
            raise GameError("끝난 대국만 재대국할 수 있습니다.")
        if room.rematch_room_id is not None:
            return  # 상대가 방금 수락했다. 화면이 새 방으로 이동한다.
        if _active_room(session, user_id) is not None:
            raise ActiveRoomError("참가 중인 다른 방이 있습니다.")

        players = session.scalars(
            select(RoomPlayer).where(RoomPlayer.room_id == room_id).order_by(RoomPlayer.seat)
        ).all()
        requested_user_ids = session.scalars(
            select(RoomPlayer.user_id).where(
                RoomPlayer.room_id == room_id, _rematch_request_is_valid()
            )
        ).all()
        others = [p.user_id for p in players if p.user_id != user_id]
        if all(other in requested_user_ids for other in others):
            if any(_active_room(session, other) is not None for other in others):
                raise GameError("상대가 다른 방에 있습니다.")
            room.rematch_room_id = _create_rematch_room(session, room, players)
        else:
            me = next(p for p in players if p.user_id == user_id)
            me.rematch_requested_at = func.now()
        room.version += 1


def cancel_rematch(user_id: int, room_id: int) -> None:
    """재대국 요청을 취소한다. 요청하지 않았으면 아무것도 하지 않는다."""
    with session_scope() as session:
        room = lock_room(session, room_id)
        me = _player(session, room_id, user_id)
        if room.rematch_room_id is None and me is not None and me.rematch_requested_at is not None:
            me.rematch_requested_at = None
            room.version += 1


def _create_rematch_room(
    session: Session, old_room: GameRoom, players: Iterable[RoomPlayer]
) -> int:
    """좌석을 한 칸씩 돌려 새 방을 만든다 (2인이면 흑백 교대)."""
    ordered = list(players)
    rotated = ordered[1:] + ordered[:1]
    room = GameRoom(
        game_key=old_room.game_key,
        title=old_room.title,
        created_by=rotated[0].user_id,
        state={"options": (old_room.state or {}).get("options")},
    )
    _start(room)
    session.add(room)
    session.flush()
    for seat, old_player in enumerate(rotated):
        session.add(
            RoomPlayer(
                room_id=room.room_id,
                seat=seat,
                user_id=old_player.user_id,
                nickname=old_player.nickname,
            )
        )
    logger.info("재대국 시작: room_id=%d → %d", old_room.room_id, room.room_id)
    return room.room_id


# --- 서비스 공용 -----------------------------------------------------------------------


def lock_users(session: Session, user_ids: Iterable[int]) -> list[AppUser]:
    return list(
        session.scalars(
            select(AppUser)
            .where(AppUser.user_id.in_(list(user_ids)))
            .order_by(AppUser.user_id)
            .with_for_update()
        )
    )


def lock_room(session: Session, room_id: int) -> GameRoom:
    room = session.scalar(select(GameRoom).where(GameRoom.room_id == room_id).with_for_update())
    if room is None:
        raise GameError("없는 방입니다.")
    return room


def touch_presence(session: Session, room_id: int, user_id: int) -> None:
    """내가 접속 중임을 기록한다. 끊겼다가 돌아왔으면 present_since를 다시 시작한다."""
    was_disconnected = or_(
        RoomPlayer.last_seen_at.is_(None),
        RoomPlayer.last_seen_at < _seconds_ago(config.PRESENCE_TIMEOUT_SECONDS),
    )
    session.execute(
        update(RoomPlayer)
        .where(RoomPlayer.room_id == room_id, RoomPlayer.user_id == user_id)
        .values(
            present_since=case((was_disconnected, func.now()), else_=RoomPlayer.present_since),
            last_seen_at=func.now(),
        )
        .execution_options(synchronize_session=False)
    )


def read_poll(session: Session, room_id: int, user_id: int) -> RoomPoll:
    rows = session.execute(
        select(
            GameRoom.version,
            RoomPlayer.user_id,
            _seconds_since(RoomPlayer.last_seen_at),
            _seconds_since(RoomPlayer.present_since),
        )
        .join(RoomPlayer, RoomPlayer.room_id == GameRoom.room_id)
        .where(GameRoom.room_id == room_id)
    ).all()
    if not rows:
        raise GameError("없는 방입니다.")
    return RoomPoll(
        version=rows[0][0],
        opponent_away_seconds=max(
            (float(away or 0) for _, uid, away, _ in rows if uid != user_id), default=0.0
        ),
        my_present_seconds=next(
            (float(present or 0) for _, uid, _, present in rows if uid == user_id), 0.0
        ),
        away_seconds={uid: float(away or 0) for _, uid, away, _ in rows},
    )


def _seconds_ago(seconds: float) -> ColumnElement[datetime]:
    return func.now() - timedelta(seconds=seconds)


def _seconds_since(column: InstrumentedAttribute[datetime | None]) -> ColumnElement[float]:
    return func.extract("epoch", func.now() - column)


def _rematch_request_is_valid() -> ColumnElement[bool]:
    return RoomPlayer.rematch_requested_at > _seconds_ago(config.REMATCH_REQUEST_SECONDS)


def _is_host() -> ColumnElement[bool]:
    return (RoomPlayer.room_id == GameRoom.room_id) & (RoomPlayer.user_id == GameRoom.created_by)


def _summary(room: GameRoom, host_nickname: str) -> RoomSummary:
    options = (room.state or {}).get("options") or {}
    return RoomSummary(
        room.room_id,
        room.game_key,
        room.title,
        room.status,
        host_nickname,
        room.created_at,
        dict(options),
    )


def _nickname(user: AppUser) -> str:
    return user.default_nickname or user.login_id[: config.NICKNAME_MAX_LENGTH]


def _player(session: Session, room_id: int, user_id: int) -> RoomPlayer | None:
    return session.scalar(
        select(RoomPlayer).where(RoomPlayer.room_id == room_id, RoomPlayer.user_id == user_id)
    )


def _active_room(session: Session, user_id: int) -> GameRoom | None:
    return session.scalar(
        select(GameRoom)
        .join(RoomPlayer, RoomPlayer.room_id == GameRoom.room_id)
        .where(RoomPlayer.user_id == user_id, GameRoom.status.in_(ACTIVE_STATUSES))
        .order_by(GameRoom.room_id.desc())
        .limit(1)
    )


def _ensure_no_active_room(session: Session, user_id: int) -> None:
    if _active_room(session, user_id) is not None:
        raise ActiveRoomError("이미 참가 중인 방이 있습니다. 위쪽의 '내 방'에서 이어서 하세요.")


def _start(room: GameRoom) -> None:
    options = (room.state or {}).get("options")
    rules = get_rules(room.game_key)
    state = initial_state_for(rules, options)
    room.status = RoomStatus.PLAYING
    room.current_seat = first_turn(rules, state)
    room.state = stamp_deadline(
        state, room.current_seat, simultaneous=bool(simultaneous_seats(rules, state))
    )
    room.started_at = func.now()


def stamp_deadline(state: State, current_seat: int | None, simultaneous: bool = False) -> State:
    """시간 제한이 있는 게임이면 지금 차례의 마감 시각(epoch 초)을 적은 새 상태를 반환한다.

    `simultaneous`이면 차례 좌석이 없어도 모두가 고를 마감 시각을 적는다.
    """
    limit = state.get("time_limit") or 0
    if not limit:
        return state
    running = current_seat is not None or simultaneous
    deadline = time.time() + limit if running else None
    return {**state, "turn_deadline": deadline}
