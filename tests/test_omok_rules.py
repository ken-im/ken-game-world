from __future__ import annotations

import copy

import pytest

from kgw.games.base import MoveResult, State
from kgw.games.omok.rules import OmokRules

BLACK, WHITE = 0, 1
rules = OmokRules()


def board_with(stones: list[tuple[int, int]], seat: int = BLACK) -> State:
    state = rules.initial_state()
    for x, y in stones:
        state["board"][y][x] = seat
    return state


def play(state: State, x: int, y: int, seat: int = BLACK) -> MoveResult:
    assert rules.validate_move(state, seat, {"x": x, "y": y}) is None
    return rules.apply_move(state, seat, {"x": x, "y": y})


LINES = {
    "가로": [(x, 7) for x in range(3, 8)],
    "세로": [(7, y) for y in range(3, 8)],
    "대각선 ↘": [(i, i) for i in range(3, 8)],
    "대각선 ↗": [(i, 14 - i) for i in range(3, 8)],
    "위 가장자리": [(x, 0) for x in range(5)],
    "아래 가장자리 끝": [(x, 14) for x in range(10, 15)],
    "오른쪽 가장자리": [(14, y) for y in range(10, 15)],
    "구석 대각선": [(i, i) for i in range(10, 15)],
    "구석 반대 대각선": [(14 - i, i) for i in range(5)],
}


@pytest.mark.parametrize("line", LINES.values(), ids=LINES.keys())
@pytest.mark.parametrize("last", range(5))  # 끝을 채우든 가운데를 채우든 승리
@pytest.mark.parametrize("seat", [BLACK, WHITE])
def test_five_wins(line: list[tuple[int, int]], last: int, seat: int) -> None:
    others = [p for i, p in enumerate(line) if i != last]
    result = play(board_with(others, seat), *line[last], seat)
    assert result.finished
    assert result.winner_seat == seat
    assert result.reason == "FIVE_IN_A_ROW"
    assert result.next_seat is None


def test_six_wins() -> None:
    state = board_with([(0, 7), (1, 7), (2, 7), (4, 7), (5, 7)])
    assert play(state, 3, 7).winner_seat == BLACK


def test_four_does_not_win() -> None:
    result = play(board_with([(3, 7), (4, 7), (5, 7)]), 6, 7)
    assert not result.finished
    assert result.next_seat == WHITE


def test_line_broken_by_opponent_does_not_win() -> None:
    state = board_with([(0, 7), (1, 7), (3, 7), (4, 7)])
    state["board"][7][2] = WHITE
    assert not play(state, 5, 7).finished


def test_line_does_not_wrap_to_next_row() -> None:
    assert not play(board_with([(12, 3), (13, 3), (0, 4), (1, 4)]), 14, 3).finished


def _full_board_without_five() -> State:
    """어느 방향으로도 5개가 이어지지 않게 채운 보드."""
    state = rules.initial_state()
    for y in range(15):
        for x in range(15):
            state["board"][y][x] = (x + 2 * y) // 2 % 2
    return state


def test_draw_when_board_is_full() -> None:
    state = _full_board_without_five()
    seat = state["board"][14][14]
    state["board"][14][14] = None
    result = play(state, 14, 14, seat)
    assert result.finished
    assert result.winner_seat is None
    assert result.reason == "BOARD_FULL"


def test_five_on_last_cell_wins() -> None:
    state = _full_board_without_five()
    for x in range(10, 14):
        state["board"][14][x] = BLACK
    state["board"][14][14] = None
    result = play(state, 14, 14, BLACK)
    assert result.winner_seat == BLACK
    assert result.reason == "FIVE_IN_A_ROW"


def test_turns_alternate() -> None:
    result = play(rules.initial_state(), 7, 7, BLACK)
    assert result.next_seat == WHITE
    assert play(result.state, 8, 8, WHITE).next_seat == BLACK


def test_occupied_cell_is_rejected() -> None:
    assert rules.validate_move(board_with([(7, 7)]), WHITE, {"x": 7, "y": 7}) is not None


@pytest.mark.parametrize(
    "move",
    [
        {"x": -1, "y": 0},
        {"x": 0, "y": 15},
        {"x": 15, "y": 0},
        {"x": 1.0, "y": 1},
        {"x": True, "y": 1},
        {"x": "1", "y": 1},
        {},
    ],
)
def test_invalid_position_is_rejected(move: dict) -> None:
    assert rules.validate_move(rules.initial_state(), BLACK, move) is not None


def test_original_state_is_not_changed() -> None:
    state = rules.initial_state()
    before = copy.deepcopy(state)
    result = play(state, 7, 7)
    assert state == before
    assert result.state["board"][7][7] == BLACK
    assert result.state["last_move"] == {"x": 7, "y": 7}
    assert result.state["last_seat"] == BLACK


def test_time_limit_option_is_stored() -> None:
    state = rules.initial_state_with({"time_limit": 10})
    assert state["time_limit"] == 10
    assert state["options"] == {"time_limit": 10}
    assert state["turn_deadline"] is None
    assert state["last_move"] is None
    assert state["board"][0][0] is None
