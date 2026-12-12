"""게임 플러그인 인터페이스. Streamlit을 import하지 않는다.

V2_방 옵션(OptionSpec)과 차례 시간 제한·자동 진행 도우미 추가
V3_무르기 지원 여부와 시간 초과 기권 여부
V4_동시 행동(여러 좌석이 한꺼번에 고르는 단계)과 진행 문구 (HIT/STAY)
"""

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


class EliminationRules(GameRules, Protocol):
    """3인 이상 게임. 기권하거나 접속이 끊긴 플레이어만 빠지고 나머지끼리 계속한다.

    V1_3인 이상 게임용 탈락 인터페이스 추가 (벽바둑 Ⅱ 3·4인전)
    """

    def eliminate(self, state: State, seat: int, current_seat: int | None) -> MoveResult:
        """`seat`을 게임에서 뺀 새 상태와 다음 차례를 반환한다. 한 명만 남으면 끝낸다."""
        ...

    def out_seats(self, state: State) -> list[int]:
        """빠진 좌석들 (빠진 순서대로)."""
        ...


@dataclass(frozen=True)
class OptionSpec:
    """방을 만들 때 고르는 옵션 하나. choices는 (값, 화면 문구) 목록."""

    key: str
    label: str
    choices: tuple[tuple[Any, str], ...]
    default: Any


def game_options(rules: GameRules) -> tuple[OptionSpec, ...]:
    """게임이 제공하는 방 옵션. 없으면 빈 튜플."""
    return tuple(getattr(rules, "options", ()))


def normalize_options(rules: GameRules, options: dict[str, Any] | None) -> dict[str, Any]:
    """허용된 값만 남기고, 빠지거나 잘못된 값은 기본값으로 채운다."""
    given = options or {}
    result = {}
    for spec in game_options(rules):
        allowed = [value for value, _ in spec.choices]
        value = given.get(spec.key, spec.default)
        result[spec.key] = value if value in allowed else spec.default
    return result


def initial_state_for(rules: GameRules, options: dict[str, Any] | None) -> State:
    """옵션을 받는 게임이면 옵션을 넣어 시작 상태를 만든다."""
    if game_options(rules) and hasattr(rules, "initial_state_with"):
        return rules.initial_state_with(normalize_options(rules, options))  # type: ignore[attr-defined]
    return rules.initial_state()


def supports_undo(rules: GameRules) -> bool:
    """요청과 수락으로 마지막 수를 무를 수 있는 게임인지."""
    return bool(getattr(rules, "supports_undo", False))


def resigns_on_timeout(rules: GameRules) -> bool:
    """착수 시간이 지나면 그 차례를 기권으로 처리하는 게임인지.

    `auto_move`가 있는 게임은 시간 초과 때 그 수로 대신 둔다.
    """
    return bool(getattr(rules, "timeout_resigns", False))


def supports_elimination(rules: GameRules) -> bool:
    """3인 이상이고 탈락을 지원하는 게임인지. 2인 게임은 기존대로 상대가 이긴다."""
    return rules.max_players > 2 and hasattr(rules, "eliminate") and hasattr(rules, "out_seats")


def out_seats(rules: GameRules, state: State) -> list[int]:
    """빠진 좌석들. 탈락이 없는 게임이면 빈 목록."""
    if not supports_elimination(rules):
        return []
    return list(rules.out_seats(state))  # type: ignore[attr-defined]


def simultaneous_seats(rules: GameRules, state: State) -> list[int]:
    """모두 한꺼번에 고르는 단계에서 아직 고르지 않은 좌석들. 그런 단계가 아니면 빈 목록.

    이 단계에서는 차례 좌석(`current_seat`)이 없고, 목록의 좌석 누구나 둘 수 있다.
    """
    if not hasattr(rules, "simultaneous_seats"):
        return []
    return list(rules.simultaneous_seats(state))  # type: ignore[attr-defined]


def first_turn(rules: GameRules, state: State) -> int | None:
    """시작할 때의 차례 좌석. 동시 행동으로 시작하는 게임이면 None."""
    if simultaneous_seats(rules, state):
        return None
    first = state.get("first_seat", 0)
    return first if type(first) is int else 0


def progress_text(rules: GameRules, state: State, move_count: int) -> str:
    """방 위쪽에 보이는 진행 정도. 게임이 정하지 않으면 'N수'."""
    if hasattr(rules, "progress_text"):
        return str(rules.progress_text(state))  # type: ignore[attr-defined]
    return f"{move_count}수"
