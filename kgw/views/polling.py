"""자동 갱신 주기와 중단 판단."""

from __future__ import annotations

from dataclasses import dataclass

from kgw import config
from kgw.db.models import RoomStatus

LOBBY = "LOBBY"


@dataclass(frozen=True)
class _Policy:
    interval: int  # 갱신 주기(초)
    idle_limit: int  # 조작이나 변화가 이 시간 동안 없으면 갱신을 멈춘다(초)


def _policy(screen: str) -> _Policy:
    """`screen`은 LOBBY 또는 방 상태(RoomStatus)."""
    return {
        LOBBY: _Policy(config.LOBBY_POLL_SECONDS, config.LOBBY_IDLE_SECONDS),
        RoomStatus.WAITING: _Policy(config.ROOM_POLL_SECONDS, config.WAITING_IDLE_SECONDS),
        RoomStatus.PLAYING: _Policy(config.ROOM_POLL_SECONDS, config.PLAYING_IDLE_SECONDS),
        RoomStatus.FINISHED: _Policy(config.RESULT_POLL_SECONDS, config.RESULT_IDLE_SECONDS),
    }[screen]


def is_idle(screen: str, idle_seconds: float) -> bool:
    return idle_seconds >= _policy(screen).idle_limit


def interval_for(screen: str, idle_seconds: float) -> int | None:
    """자동 갱신 주기(초). 갱신을 멈춰야 하면 None."""
    return None if is_idle(screen, idle_seconds) else _policy(screen).interval
