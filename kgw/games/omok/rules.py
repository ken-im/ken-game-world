"""오목 규칙 (자유룰: 5개 이상 연속이면 승리, 금수 없음)."""

from __future__ import annotations

from kgw import config
from kgw.games.base import Move, MoveResult, State

# 칸의 값: None(빈칸) 또는 좌석 번호(0=흑, 1=백)
Board = list[list[int | None]]

_WIN_LENGTH = 5
_DIRECTIONS = ((1, 0), (0, 1), (1, 1), (1, -1))  # 가로, 세로, 두 대각선

REASON_FIVE = "FIVE_IN_A_ROW"
REASON_BOARD_FULL = "BOARD_FULL"


class OmokRules:
    game_key = "omok"
    display_name = "오목"
    min_players = 2
    max_players = 2
    seat_labels = ("⚫ 흑", "⚪ 백")

    def __init__(self, size: int = config.OMOK_BOARD_SIZE) -> None:
        self.size = size

    def initial_state(self) -> State:
        board: Board = [[None] * self.size for _ in range(self.size)]
        return {"size": self.size, "board": board, "last_move": None}

    def validate_move(self, state: State, seat: int, move: Move) -> str | None:
        x, y = move.get("x"), move.get("y")
        size = state["size"]
        if type(x) is not int or type(y) is not int or not (0 <= x < size and 0 <= y < size):
            return "보드 밖에는 둘 수 없습니다."
        if state["board"][y][x] is not None:
            return "이미 돌이 있는 자리입니다."
        return None

    def apply_move(self, state: State, seat: int, move: Move) -> MoveResult:
        x, y = move["x"], move["y"]
        board: Board = [row.copy() for row in state["board"]]
        board[y][x] = seat
        new_state: State = {**state, "board": board, "last_move": {"x": x, "y": y}}

        if _makes_five(board, x, y):
            return MoveResult(new_state, None, True, winner_seat=seat, reason=REASON_FIVE)
        if all(cell is not None for row in board for cell in row):
            return MoveResult(new_state, None, True, reason=REASON_BOARD_FULL)
        return MoveResult(new_state, next_seat=1 - seat)

    def describe_reason(self, reason: str) -> str:
        return {REASON_FIVE: "5목 완성", REASON_BOARD_FULL: "보드가 가득 참"}.get(reason, reason)


def _makes_five(board: Board, x: int, y: int) -> bool:
    """방금 (x, y)에 둔 돌을 지나는 네 방향 중 5개 이상 이어진 줄이 있는지 검사한다."""
    return any(
        1 + _count(board, x, y, dx, dy) + _count(board, x, y, -dx, -dy) >= _WIN_LENGTH
        for dx, dy in _DIRECTIONS
    )


def _count(board: Board, x: int, y: int, dx: int, dy: int) -> int:
    """(x, y) 다음 칸부터 한 방향으로 이어진 같은 색 돌의 수."""
    size, seat, count = len(board), board[y][x], 0
    x, y = x + dx, y + dy
    while 0 <= x < size and 0 <= y < size and board[y][x] == seat:
        count += 1
        x, y = x + dx, y + dy
    return count
