"""게임 플러그인 인터페이스. Streamlit을 import하지 않는다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

State = dict[str, Any]  # 게임 상태 (JSONB로 저장)
Move = dict[str, Any]  # 착수 내용 (JSONB로 저장)


@dataclass(frozen=True)
class MoveResult:
    state: State
    next_seat: int | None  # 다음 차례 좌석, 종료 시 None
    finished: bool = False
    winner_seat: int | None = None  # 무승부면 None
    reason: str | None = None  # "FIVE_IN_A_ROW", "BOARD_FULL" 등


class GameRules(Protocol):
    """게임 규칙. 좌석 0번이 항상 먼저 시작한다."""

    game_key: str
    display_name: str
    min_players: int
    max_players: int
    seat_labels: tuple[str, ...]  # 좌석별 표시 이름 (오목: 흑, 백)

    def initial_state(self) -> State: ...

    def validate_move(self, state: State, seat: int, move: Move) -> str | None:
        """규칙 위반이면 사유를, 정상이면 None을 반환한다."""
        ...

    def apply_move(self, state: State, seat: int, move: Move) -> MoveResult:
        """검증된 착수를 반영한다. 받은 `state`는 바꾸지 않고 새 상태를 반환한다."""
        ...

    def describe_reason(self, reason: str) -> str:
        """게임 고유의 종료 사유를 화면 문구로 바꾼다."""
        ...
