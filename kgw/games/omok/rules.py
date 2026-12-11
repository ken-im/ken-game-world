"""오목 규칙 (자유룰: 5개 이상 연속이면 승리, 금수 없음).

V2_방 옵션: 착수 시간 제한(10초/30초/1분). 시간이 지나면 그 차례의 기권으로 처리한다.
"""

from __future__ import annotations

from typing import Any

from kgw import config
from kgw.games.base import Move, MoveResult, OptionSpec, State

# 칸의 값: None(빈칸) 또는 좌석 번호(0=흑, 1=백)
Board = list[list[int | None]]

_WIN_LENGTH = 5
_DIRECTIONS = ((1, 0), (0, 1), (1, 1), (1, -1))  # 가로, 세로, 두 대각선

REASON_FIVE = "FIVE_IN_A_ROW"
REASON_BOARD_FULL = "BOARD_FULL"

# 수당 제한. 값이 초이고, 화면 문구는 방을 만들 때와 판 아래에 같이 쓴다.
TIME_LIMITS = ((10, "10초"), (30, "30초"), (60, "1분"))
OPTIONS = (
    OptionSpec("time_limit", "착수 시간 제한", TIME_LIMITS, 30),
)


class OmokRules:
    game_key = "omok"
    display_name = "오목"
    min_players = 2
    max_players = 2
    seat_labels = ("⚫ 흑", "⚪ 백")
    options = OPTIONS
    supports_undo = True  # 무르기를 요청하고 상대가 수락하면 마지막 한 수를 물린다
    timeout_resigns = True  # 착수 시간이 지나면 그 차례 플레이어의 기권

    def __init__(self, size: int = config.OMOK_BOARD_SIZE) -> None:
        self.size = size

    def initial_state(self) -> State:
        board: Board = [[None] * self.size for _ in range(self.size)]
        return {"size": self.size, "board": board, "last_move": None}

    def initial_state_with(self, options: dict[str, Any]) -> State:
        """방 옵션을 넣어 시작한다. 마감 시각은 서버가 차례마다 채운다."""
        return {
            **self.initial_state(),
            "options": dict(options),
            "time_limit": int(options.get("time_limit", 0)),
            "turn_deadline": None,
        }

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
        new_state: State = {
            **state,
            "board": board,
            "last_move": {"x": x, "y": y},
            "last_seat": seat,
        }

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
