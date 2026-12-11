"""벽바둑 Ⅱ 규칙 (2~4인전).

V1_벽바둑 Ⅱ 규칙 최초 작성: 2~4인, 배치·이동·벽 세우기·벽 부수기·영역 판정·탈락·순위
V2_방 옵션 추가: 차례 시간 제한(없음/30/60/90초, 초과 시 자동 진행), 선 플레이어 추첨, 벽 부수기 사용 여부

- 2인전: 7×7 판, 각자 집 모양 말 4개. 2개씩은 정해진 자리에서 시작하고 나머지 2개씩을
  0 → 1 → 1 → 0 순서로 놓는다. 말은 상하좌우 0~2칸(꺾기·제자리 가능) 움직인다.
- 3인전(7×7)·4인전(9×9): 각자 동그라미 1개와 네모 1개. 미리 놓인 말 없이
  0 → 1 → … → n-1 → n-1 → … → 0 순서로 놓는다(먼저 놓는 말이 동그라미).
  동그라미는 한 칸 또는 ㄱ자, 네모는 한 칸 또는 같은 방향 두 칸. 제자리는 없다.
- 움직인 말이 선 칸의 한 면에 반드시 벽을 세운다. 벽과 말은 통과할 수 없다.
- 벽 부수기: 각자 한 번, 이동 전에 내 말이 선 칸에 붙은 벽 하나를 없앤다.
- 모든 영역이 갈라지면 끝. 내 말만 있는 영역의 칸 수 합으로 순위를 매기고,
  같으면 가장 큰 영역이 큰 쪽이 앞선다.
- 3·4인전에서 기권하거나 접속이 끊긴 사람은 말을 판에서 치우고 빠진다.
  나머지끼리 계속하고, 한 명만 남으면 그 사람이 이긴다. 빠진 사람은 늦게 빠질수록 높은 순위.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from kgw.games.base import Move, MoveResult, OptionSpec, State

DIRECTIONS: dict[str, tuple[int, int]] = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}
PERPENDICULAR = {"U": ("L", "R"), "D": ("L", "R"), "L": ("U", "D"), "R": ("U", "D")}

SEAT_LABELS = ("🌸 분홍", "🌿 초록", "🌼 노랑", "🩵 하늘")
BOARD_SIZE = {2: 7, 3: 7, 4: 9}
FIXED_PIECES_2P = ((0, 1, 1), (0, 5, 5), (1, 5, 1), (1, 1, 5))  # (좌석, x, y)
TWO_PLAYER_STEPS = 2

REASON_AREA = "AREA"
REASON_BIGGEST = "BIGGEST_AREA"
REASON_TIE = "AREA_TIE"
REASON_LAST = "LAST_PLAYER"

Cell = tuple[int, int]
Piece = dict[str, Any]

OPTIONS = (
    OptionSpec(
        "time_limit",
        "차례별 시간 제한",
        ((0, "없음"), (30, "30초"), (60, "60초"), (90, "90초")),
        60,
    ),
    OptionSpec("first", "선 플레이어", (("random", "추첨"), ("host", "방장")), "random"),
    OptionSpec("wall_break", "벽 부수기 (각자 1회)", ((True, "사용"), (False, "사용 안 함")), True),
)
_PLAIN_OPTIONS = {"time_limit": 0, "first": "host", "wall_break": True}


class WallGoRules:
    display_name: str
    game_key: str
    min_players: int
    max_players: int
    seat_labels: tuple[str, ...]
    options = OPTIONS

    def __init__(self, players: int) -> None:
        if players not in BOARD_SIZE:
            raise ValueError(f"벽바둑 Ⅱ는 2~4인만 지원합니다: {players}")
        self.players = players
        self.game_key = f"wallgo{players}"
        self.display_name = f"벽바둑 Ⅱ ({players}인)"
        self.min_players = self.max_players = players
        self.seat_labels = SEAT_LABELS[:players]

    # --- 게임 인터페이스 ---------------------------------------------------------------

    def initial_state(self) -> State:
        """옵션 없이 시작: 좌석 0이 선, 시간 제한 없음, 벽 부수기 사용."""
        return self.initial_state_with(_PLAIN_OPTIONS)

    def initial_state_with(self, options: dict[str, Any]) -> State:
        n, size = self.players, BOARD_SIZE[self.players]
        first = random.randrange(n) if options.get("first") == "random" else 0
        seats = [(first + i) % n for i in range(n)]
        if n == 2:
            pieces = [{"seat": s, "x": x, "y": y, "kind": "house"} for s, x, y in FIXED_PIECES_2P]
            order = [seats[0], seats[1], seats[1], seats[0]]
        else:
            pieces = []
            order = seats + seats[::-1]
        state: State = {
            "options": dict(options),
            "time_limit": int(options.get("time_limit", 0)),
            "wall_break": bool(options.get("wall_break", True)),
            "first_seat": first,
            "turn_deadline": None,  # 서버가 차례마다 채운다 (epoch 초)
            "players": n,
            "size": size,
            "phase": "place",
            "place_order": order,
            "place_index": 0,
            "pieces": pieces,
            "walls_right": [[False] * size for _ in range(size)],  # (x, y)와 (x+1, y) 사이
            "walls_down": [[False] * size for _ in range(size)],  # (x, y)와 (x, y+1) 사이
            "broken": [False] * n,
            "out": [],  # 빠진 좌석, 빠진 순서대로
            "last": None,
            "ranking": None,
        }
        _update_score(state)
        return state

    def validate_move(self, state: State, seat: int, move: Move) -> str | None:
        if seat in state["out"]:
            return "이미 빠진 플레이어입니다."
        kind = move.get("type")
        if state["phase"] == "place":
            if kind != "place":
                return "지금은 말을 놓을 차례입니다."
            cell = _cell(move.get("x"), move.get("y"), state["size"])
            if cell is None:
                return "판 밖에는 놓을 수 없습니다."
            if piece_at(state, cell) is not None:
                return "이미 말이 있는 칸입니다."
            return None

        if kind != "move":
            return "말을 옮기고 벽을 세워 주세요."
        work = copy.deepcopy(state)
        broken = move.get("break")
        if broken is not None:
            error = _validate_break(work, seat, broken)
            if error is not None:
                return error
            set_wall(work, (broken["x"], broken["y"]), broken["dir"], False)

        start = _pair(move.get("from"), state["size"])
        end = _pair(move.get("to"), state["size"])
        if start is None or end is None:
            return "말의 위치가 올바르지 않습니다."
        piece = piece_at(work, start)
        if piece is None or piece["seat"] != seat:
            return "내 말을 골라 주세요."
        if end not in reachable(work, piece):
            return "그 칸으로는 옮길 수 없습니다."
        side = move.get("wall")
        if side not in DIRECTIONS or wall_at(work, end, side):
            return "벽을 세울 수 없는 자리입니다."
        return None

    def apply_move(self, state: State, seat: int, move: Move) -> MoveResult:
        new = copy.deepcopy(state)
        if new["phase"] == "place":
            return _apply_place(new, seat, move)

        broken = move.get("break")
        if broken is not None:
            set_wall(new, (broken["x"], broken["y"]), broken["dir"], False)
            new["broken"][seat] = True
        start, end = tuple(move["from"]), tuple(move["to"])
        piece = piece_at(new, start)
        assert piece is not None
        piece["x"], piece["y"] = end
        set_wall(new, end, move["wall"], True)
        new["last"] = {
            "seat": seat,
            "from": list(start),
            "to": list(end),
            "wall": move["wall"],
            "broke": broken is not None,
        }
        return _continue(new, seat)

    def eliminate(self, state: State, seat: int, current_seat: int | None) -> MoveResult:
        """기권하거나 접속이 끊긴 플레이어를 뺀다. 말은 판에서 치우고 벽은 남긴다."""
        new = copy.deepcopy(state)
        if seat in new["out"]:
            return MoveResult(state=new, next_seat=current_seat)
        new["out"].append(seat)
        new["pieces"] = [p for p in new["pieces"] if p["seat"] != seat]
        new["last"] = {"seat": seat, "out": True}
        if len(active_seats(new)) == 1:
            _update_score(new)
            return _finish(new)
        if new["phase"] == "place":
            _skip_out_placements(new)
            if new["phase"] == "place":
                _update_score(new)
                return MoveResult(state=new, next_seat=new["place_order"][new["place_index"]])
            return _continue(new, _before_first(new))  # 배치가 막 끝났으면 선부터
        if current_seat == seat or current_seat is None:
            return _continue(new, seat)
        _update_score(new)
        if new["finished"]:
            return _finish(new)
        if can_act(new, current_seat):
            return MoveResult(state=new, next_seat=current_seat)
        return _continue(new, current_seat)

    def auto_move(self, state: State, seat: int, rng: random.Random | None = None) -> Move:
        """시간 초과 때 대신 둘 수. 배치는 빈 칸 아무 곳, 이동은 제자리(가능하면)나
        아무 칸으로 옮긴 뒤 아무 벽이나 세운다. 벽 부수기는 쓰지 않는다."""
        rng = rng or random.Random()
        size = state["size"]
        if state["phase"] == "place":
            empty = [
                (x, y)
                for y in range(size)
                for x in range(size)
                if piece_at(state, (x, y)) is None
            ]
            x, y = rng.choice(empty)
            return {"type": "place", "x": x, "y": y, "auto": True}
        movable = [p for p in state["pieces"] if p["seat"] == seat and reachable(state, p)]
        piece = rng.choice(movable)
        start = (piece["x"], piece["y"])
        cells = reachable(state, piece)
        end = start if start in cells else rng.choice(sorted(cells))
        moved = copy.deepcopy(state)
        moved_piece = piece_at(moved, start)
        assert moved_piece is not None
        moved_piece["x"], moved_piece["y"] = end
        side = rng.choice(buildable_sides(moved, end))
        return {"type": "move", "from": list(start), "to": list(end), "wall": side, "auto": True}

    def out_seats(self, state: State) -> list[int]:
        return list(state.get("out", []))

    def describe_reason(self, reason: str) -> str:
        return {
            REASON_AREA: "영역 합이 가장 넓음",
            REASON_BIGGEST: "영역 합 동점, 가장 큰 영역으로 판정",
            REASON_TIE: "1위 동점",
            REASON_LAST: "다른 플레이어가 모두 빠짐",
        }.get(reason, reason)


# --- 이동과 벽 -----------------------------------------------------------------------


def reachable(state: State, piece: Piece) -> set[Cell]:
    """말이 갈 수 있는 칸. 도착 칸에 세울 벽이 하나도 없으면 제외한다."""
    start = (piece["x"], piece["y"])
    if piece["kind"] == "house":
        cells = _reach_free(state, start)
    else:
        cells = _reach_shaped(state, start, square=piece["kind"] == "square")
    return {cell for cell in cells if buildable_sides(state, cell)}


def _reach_free(state: State, start: Cell) -> set[Cell]:
    """2인전: 0~2칸, 꺾기와 제자리 가능."""
    seen, frontier = {start}, [start]
    for _ in range(TWO_PLAYER_STEPS):
        next_frontier = []
        for cell in frontier:
            for side in DIRECTIONS:
                target = _step(state, cell, side)
                if target is not None and target not in seen:
                    seen.add(target)
                    next_frontier.append(target)
        frontier = next_frontier
    return seen


def _reach_shaped(state: State, start: Cell, square: bool) -> set[Cell]:
    """3·4인전: 동그라미는 한 칸 또는 ㄱ자, 네모는 한 칸 또는 같은 방향 두 칸."""
    cells: set[Cell] = set()
    for side in DIRECTIONS:
        first = _step(state, start, side)
        if first is None:
            continue
        cells.add(first)
        for turn in (side,) if square else PERPENDICULAR[side]:
            second = _step(state, first, turn)
            if second is not None and second != start:
                cells.add(second)
    return cells


def _step(state: State, cell: Cell, side: str) -> Cell | None:
    """한 칸 이동. 벽이나 말이 막으면 None."""
    if wall_at(state, cell, side):
        return None
    dx, dy = DIRECTIONS[side]
    target = (cell[0] + dx, cell[1] + dy)
    return None if piece_at(state, target) is not None else target


def can_act(state: State, seat: int) -> bool:
    return any(reachable(state, p) for p in state["pieces"] if p["seat"] == seat)


def active_seats(state: State) -> list[int]:
    return [s for s in range(state["players"]) if s not in state["out"]]


def regions(state: State) -> list[tuple[list[Cell], set[int]]]:
    """벽으로 나뉜 영역마다 (칸 목록, 그 안에 말이 있는 좌석들)."""
    size = state["size"]
    where = {(p["x"], p["y"]): p["seat"] for p in state["pieces"]}
    seen: set[Cell] = set()
    result = []
    for y in range(size):
        for x in range(size):
            if (x, y) in seen:
                continue
            cells, stack = [], [(x, y)]
            seen.add((x, y))
            while stack:
                cell = stack.pop()
                cells.append(cell)
                for side, (dx, dy) in DIRECTIONS.items():
                    target = (cell[0] + dx, cell[1] + dy)
                    if not wall_at(state, cell, side) and target not in seen:
                        seen.add(target)
                        stack.append(target)
            result.append((cells, {where[c] for c in cells if c in where}))
    return result


def buildable_sides(state: State, cell: Cell) -> list[str]:
    return [side for side in DIRECTIONS if not wall_at(state, cell, side)]


def is_edge(state: State, cell: Cell, side: str) -> bool:
    x, y = cell
    last = state["size"] - 1
    return {"U": y == 0, "D": y == last, "L": x == 0, "R": x == last}[side]


def wall_at(state: State, cell: Cell, side: str) -> bool:
    """판 테두리도 벽으로 본다."""
    if is_edge(state, cell, side):
        return True
    x, y = cell
    if side == "R":
        return state["walls_right"][y][x]
    if side == "L":
        return state["walls_right"][y][x - 1]
    if side == "D":
        return state["walls_down"][y][x]
    return state["walls_down"][y - 1][x]


def set_wall(state: State, cell: Cell, side: str, value: bool) -> None:
    x, y = cell
    if side == "R":
        state["walls_right"][y][x] = value
    elif side == "L":
        state["walls_right"][y][x - 1] = value
    elif side == "D":
        state["walls_down"][y][x] = value
    else:
        state["walls_down"][y - 1][x] = value


def piece_at(state: State, cell: Cell) -> Piece | None:
    return next((p for p in state["pieces"] if (p["x"], p["y"]) == tuple(cell)), None)


# --- 차례와 판정 ---------------------------------------------------------------------


def _apply_place(state: State, seat: int, move: Move) -> MoveResult:
    n = state["players"]
    kind = "house" if n == 2 else ("square" if _count(state, seat) else "circle")
    state["pieces"].append({"seat": seat, "x": move["x"], "y": move["y"], "kind": kind})
    state["last"] = {"seat": seat, "to": [move["x"], move["y"]], "placed": True}
    state["place_index"] += 1
    _skip_out_placements(state)
    if state["phase"] == "place":
        _update_score(state)
        return MoveResult(state=state, next_seat=state["place_order"][state["place_index"]])
    return _continue(state, _before_first(state))  # 배치가 끝나면 선부터 움직인다


def _before_first(state: State) -> int:
    """_continue는 다음 좌석부터 찾으므로, 선 바로 앞 좌석을 넘긴다."""
    return (state.get("first_seat", 0) - 1) % state["players"]


def _skip_out_placements(state: State) -> None:
    """빠진 좌석의 배치 차례를 건너뛰고, 다 놓았으면 이동 단계로 넘긴다."""
    order = state["place_order"]
    while state["place_index"] < len(order) and order[state["place_index"]] in state["out"]:
        state["place_index"] += 1
    if state["place_index"] >= len(order):
        state["phase"] = "play"


def _continue(state: State, after_seat: int) -> MoveResult:
    """점수를 갱신하고, 끝났으면 판정하고, 아니면 다음에 움직일 수 있는 좌석을 찾는다."""
    _update_score(state)
    if state["finished"]:
        return _finish(state)
    n = state["players"]
    for k in range(1, n + 1):
        candidate = (after_seat + k) % n
        if candidate not in state["out"] and can_act(state, candidate):
            return MoveResult(state=state, next_seat=candidate)
    return _finish(state)


def _finish(state: State) -> MoveResult:
    state["phase"] = "end"
    active = active_seats(state)
    score, biggest = state["score"], state["biggest"]
    key = {s: (score[s], biggest[s]) for s in active}
    ordered = sorted(active, key=lambda s: key[s], reverse=True)
    ranking = []
    for seat in ordered:
        place = 1 + sum(1 for other in active if key[other] > key[seat])
        ranking.append({"seat": seat, "place": place, "score": score[seat], "out": False})
    for i, seat in enumerate(reversed(state["out"])):
        ranking.append({"seat": seat, "place": len(active) + 1 + i, "score": 0, "out": True})
    state["ranking"] = ranking

    top = [r["seat"] for r in ranking if r["place"] == 1]
    if len(active) == 1:
        winner, reason = active[0], REASON_LAST
    elif len(top) > 1:
        winner, reason = None, REASON_TIE
    else:
        runner_up = next(r["seat"] for r in ranking if r["place"] == 2)
        same_area = score[top[0]] == score[runner_up]
        winner, reason = top[0], (REASON_BIGGEST if same_area else REASON_AREA)
    return MoveResult(state=state, next_seat=None, finished=True, winner_seat=winner, reason=reason)


def _update_score(state: State) -> None:
    """혼자 차지한 영역의 칸 수 합, 가장 큰 영역, 칸별 주인, 모든 영역이 갈라졌는지."""
    n = state["players"]
    score, biggest, owner = [0] * n, [0] * n, {}
    finished = True
    for cells, owners in regions(state):
        if len(owners) == 1:
            seat = next(iter(owners))
            score[seat] += len(cells)
            biggest[seat] = max(biggest[seat], len(cells))
            for x, y in cells:
                owner[f"{x},{y}"] = seat
        elif len(owners) > 1:
            finished = False
    state["score"], state["biggest"], state["owner"] = score, biggest, owner
    state["finished"] = finished and state["phase"] != "place"


def _validate_break(state: State, seat: int, broken: Any) -> str | None:
    if not state.get("wall_break", True):
        return "벽 부수기를 쓰지 않는 방입니다."
    if state["broken"][seat]:
        return "벽 부수기는 이미 사용했습니다."
    if not isinstance(broken, dict):
        return "부술 벽이 올바르지 않습니다."
    cell = _cell(broken.get("x"), broken.get("y"), state["size"])
    side = broken.get("dir")
    if cell is None or side not in DIRECTIONS:
        return "부술 벽이 올바르지 않습니다."
    piece = piece_at(state, cell)
    if piece is None or piece["seat"] != seat:
        return "내 말이 선 칸에 붙은 벽만 부술 수 있습니다."
    if is_edge(state, cell, side) or not wall_at(state, cell, side):
        return "부술 벽이 없습니다."
    return None


def _count(state: State, seat: int) -> int:
    return sum(1 for p in state["pieces"] if p["seat"] == seat)


def _cell(x: Any, y: Any, size: int) -> Cell | None:
    if type(x) is not int or type(y) is not int or not (0 <= x < size and 0 <= y < size):
        return None
    return x, y


def _pair(value: Any, size: int) -> Cell | None:
    if not isinstance(value, list | tuple) or len(value) != 2:
        return None
    return _cell(value[0], value[1], size)
