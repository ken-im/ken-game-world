"""벽바둑 Ⅱ 규칙 테스트.

V1_벽바둑 Ⅱ 2~4인 규칙 테스트 최초 작성
"""

from __future__ import annotations

import copy
import random

import pytest

from kgw.games.base import Move, MoveResult, State
from kgw.games.wallgo.rules import (
    REASON_AREA,
    REASON_LAST,
    WallGoRules,
    piece_at,
    reachable,
    set_wall,
)

rules2, rules3, rules4 = WallGoRules(2), WallGoRules(3), WallGoRules(4)


def play(rules: WallGoRules, state: State, seat: int, move: Move) -> MoveResult:
    error = rules.validate_move(state, seat, move)
    assert error is None, error
    return rules.apply_move(state, seat, move)


def place_all(rules: WallGoRules, cells: list[tuple[int, int]]) -> tuple[State, int]:
    """배치 순서대로 말을 놓고 (상태, 다음 좌석)을 반환한다."""
    state, seat = rules.initial_state(), 0
    for x, y in cells:
        result = play(rules, state, seat, {"type": "place", "x": x, "y": y})
        state, seat = result.state, result.next_seat
    return state, seat


def test_definitions() -> None:
    assert (rules2.game_key, rules3.game_key, rules4.game_key) == ("wallgo2", "wallgo3", "wallgo4")
    assert rules2.initial_state()["size"] == 7
    assert rules4.initial_state()["size"] == 9
    assert len(rules2.initial_state()["pieces"]) == 4  # 2인전은 4개가 미리 놓인다
    assert rules3.initial_state()["pieces"] == []


def test_two_player_placement_order_then_play() -> None:
    state = rules2.initial_state()
    seats = []
    for x, y in [(3, 3), (0, 0), (6, 6), (3, 0)]:
        seats.append(state["place_order"][state["place_index"]])
        result = play(rules2, state, seats[-1], {"type": "place", "x": x, "y": y})
        state = result.state
    assert seats == [0, 1, 1, 0]
    assert state["phase"] == "play"
    assert result.next_seat == 0


def test_cannot_place_on_piece() -> None:
    state = rules2.initial_state()
    assert "이미 말이" in (rules2.validate_move(state, 0, {"type": "place", "x": 1, "y": 1}) or "")


def test_three_player_snake_order_and_shapes() -> None:
    state, seat = place_all(rules3, [(0, 0), (6, 0), (0, 6), (6, 6), (3, 0), (3, 6)])
    assert state["phase"] == "play"
    assert seat == 0
    kinds = {(p["seat"], p["kind"]) for p in state["pieces"]}
    assert kinds == {(s, k) for s in range(3) for k in ("circle", "square")}
    # 0 → 1 → 2 → 2 → 1 → 0: 좌석 2는 (0, 6)이 동그라미, (6, 6)이 네모
    assert piece_at(state, (0, 6))["kind"] == "circle"
    assert piece_at(state, (6, 6))["kind"] == "square"


def test_house_moves_up_to_two_with_turns_and_stay() -> None:
    state, _ = place_all(rules2, [(3, 3), (0, 0), (6, 6), (6, 0)])
    piece = piece_at(state, (3, 3))
    cells = reachable(state, piece)
    assert (3, 3) in cells  # 제자리
    assert {(3, 1), (5, 3), (4, 4), (2, 2)} <= cells  # 직진 2칸, 꺾기
    assert (3, 0) not in cells and (4, 5) not in cells  # 3칸은 안 됨


def test_circle_and_square_moves() -> None:
    state, _ = place_all(rules3, [(3, 3), (0, 0), (6, 0), (0, 6), (6, 6), (3, 6)])
    circle = piece_at(state, (3, 3))
    assert circle["kind"] == "circle"
    assert reachable(state, circle) == {
        (3, 2),
        (3, 4),
        (2, 3),
        (4, 3),
        (2, 2),
        (4, 2),
        (2, 4),
        (4, 4),
    }
    square = piece_at(state, (3, 6))
    assert square["kind"] == "square"
    assert reachable(state, square) == {(3, 5), (3, 4), (2, 6), (1, 6), (4, 6), (5, 6)}


def test_walls_and_pieces_block() -> None:
    state, _ = place_all(rules2, [(3, 3), (0, 0), (6, 6), (6, 0)])
    set_wall(state, (3, 3), "U", True)
    state["pieces"].append({"seat": 1, "x": 4, "y": 3, "kind": "house"})
    cells = reachable(state, piece_at(state, (3, 3)))
    assert (3, 2) not in cells and (3, 1) not in cells  # 벽
    assert (4, 3) not in cells and (5, 3) not in cells  # 말


def test_move_builds_wall_and_rejects_bad_moves() -> None:
    state, seat = place_all(rules2, [(3, 3), (0, 0), (6, 6), (6, 0)])
    bad = {"type": "move", "from": [3, 3], "to": [3, 0], "wall": "D"}
    assert rules2.validate_move(state, seat, bad) == "그 칸으로는 옮길 수 없습니다."
    assert rules2.validate_move(state, seat, {**bad, "from": [5, 1]}) == "내 말을 골라 주세요."
    result = play(rules2, state, seat, {"type": "move", "from": [3, 3], "to": [3, 2], "wall": "U"})
    assert piece_at(result.state, (3, 2))["seat"] == 0
    assert result.state["walls_down"][1][3] is True
    assert result.next_seat == 1
    assert state["walls_down"][1][3] is False  # 원래 상태는 그대로


def test_wall_break_once() -> None:
    state, seat = place_all(rules2, [(3, 3), (0, 0), (6, 6), (6, 0)])
    set_wall(state, (3, 3), "R", True)
    move = {
        "type": "move",
        "from": [3, 3],
        "to": [4, 3],
        "wall": "D",
        "break": {"x": 3, "y": 3, "dir": "R"},
    }
    result = play(rules2, state, seat, move)
    assert result.state["broken"][0] is True
    again = copy.deepcopy(result.state)
    set_wall(again, (4, 3), "U", True)
    second = {
        "type": "move",
        "from": [4, 3],
        "to": [4, 3],
        "wall": "R",
        "break": {"x": 4, "y": 3, "dir": "U"},
    }
    assert "이미 사용" in (rules2.validate_move(again, 0, second) or "")
    not_mine = {
        "type": "move",
        "from": [5, 1],
        "to": [5, 1],
        "wall": "D",
        "break": {"x": 4, "y": 3, "dir": "D"},
    }
    assert "내 말이 선 칸" in (rules2.validate_move(result.state, 1, not_mine) or "")


def test_game_ends_when_regions_split_and_ranks() -> None:
    state, _ = place_all(rules2, [(3, 3), (0, 3), (6, 3), (3, 0)])
    # 가운데 세로줄 x=2|3 사이를 벽으로 막고, 마지막 한 칸은 이동으로 막는다
    for y in range(7):
        if y != 6:
            set_wall(state, (2, y), "R", True)
    # 좌석 0 말: (1,1), (5,5), (3,3), (3,0) / 좌석 1 말: (5,1), (1,5), (0,3), (6,3)
    # 좌석 1의 오른쪽 말을 왼쪽으로 옮겨 오른쪽을 좌석 0만 남게 한다
    state["pieces"] = [p for p in state["pieces"] if not (p["seat"] == 1 and p["x"] >= 3)]
    state["pieces"] = [p for p in state["pieces"] if not (p["seat"] == 0 and p["x"] < 3)]
    result = play(rules2, state, 0, {"type": "move", "from": [3, 3], "to": [3, 5], "wall": "D"})
    assert not result.finished  # (2,6)|(3,6) 사이는 아직 열려 있다
    result = play(
        rules2,
        result.state,
        result.next_seat,
        {"type": "move", "from": [1, 5], "to": [2, 6], "wall": "R"},
    )
    assert result.finished
    assert result.winner_seat == 0 and result.reason == REASON_AREA
    ranking = result.state["ranking"]
    assert [r["seat"] for r in ranking] == [0, 1]
    assert ranking[0]["score"] == 28 and ranking[1]["score"] == 21


def test_elimination_continues_and_last_player_wins() -> None:
    state, seat = place_all(rules3, [(0, 0), (6, 0), (0, 6), (6, 6), (3, 0), (3, 6)])
    result = rules3.eliminate(state, 1, current_seat=seat)
    assert not result.finished
    assert result.next_seat == 0
    assert all(p["seat"] != 1 for p in result.state["pieces"])
    assert rules3.out_seats(result.state) == [1]
    assert "빠진" in (rules3.validate_move(result.state, 1, {"type": "move"}) or "")

    # 좌석 0이 두면 빠진 좌석 1을 건너뛰고 좌석 2 차례
    move = {"type": "move", "from": [0, 0], "to": [1, 0], "wall": "D"}
    result = play(rules3, result.state, 0, move)
    assert result.next_seat == 2

    result = rules3.eliminate(result.state, 0, current_seat=2)
    assert result.finished
    assert (result.winner_seat, result.reason) == (2, REASON_LAST)
    assert [(r["seat"], r["place"]) for r in result.state["ranking"]] == [(2, 1), (0, 2), (1, 3)]


def test_elimination_during_placement_skips_turns() -> None:
    state = rules3.initial_state()
    state = play(rules3, state, 0, {"type": "place", "x": 0, "y": 0}).state
    result = rules3.eliminate(state, 1, current_seat=1)
    assert result.next_seat == 2
    result = play(rules3, result.state, 2, {"type": "place", "x": 6, "y": 6})
    assert result.next_seat == 2  # 0 → 1 → 2 → 2 → 1 → 0 에서 1은 건너뜀
    result = play(rules3, result.state, 2, {"type": "place", "x": 6, "y": 0})
    assert result.next_seat == 0
    result = play(rules3, result.state, 0, {"type": "place", "x": 0, "y": 6})
    assert result.state["phase"] == "play"
    assert result.next_seat == 0


@pytest.mark.parametrize("rules", [rules2, rules3, rules4], ids=["2인", "3인", "4인"])
def test_random_games_always_finish(rules: WallGoRules) -> None:
    rng = random.Random(7)
    for _ in range(20):
        state, seat = rules.initial_state(), 0
        size = state["size"]
        for _ in range(500):
            if state["phase"] == "place":
                empty = [
                    (x, y)
                    for x in range(size)
                    for y in range(size)
                    if piece_at(state, (x, y)) is None
                ]
                x, y = rng.choice(empty)
                result = play(rules, state, seat, {"type": "place", "x": x, "y": y})
            else:
                options = [
                    (p, cell)
                    for p in state["pieces"]
                    if p["seat"] == seat
                    for cell in reachable(state, p)
                ]
                piece, cell = rng.choice(options)
                sides = [
                    d
                    for d in "UDLR"
                    if rules.validate_move(
                        state,
                        seat,
                        {
                            "type": "move",
                            "from": [piece["x"], piece["y"]],
                            "to": list(cell),
                            "wall": d,
                        },
                    )
                    is None
                ]
                move = {
                    "type": "move",
                    "from": [piece["x"], piece["y"]],
                    "to": list(cell),
                    "wall": rng.choice(sides),
                }
                result = play(rules, state, seat, move)
            if result.finished:
                break
            state, seat = result.state, result.next_seat
        assert result.finished
        assert result.state["ranking"] is not None


# --- 방 옵션 (V2) ---------------------------------------------------------------------


@pytest.mark.parametrize("rules", [rules2, rules3, rules4], ids=["2인", "3인", "4인"])
def test_first_player_draw_rotates_order(
    rules: WallGoRules, monkeypatch: pytest.MonkeyPatch
) -> None:
    n = rules.players
    last = n - 1
    monkeypatch.setattr(random, "randrange", lambda _: last)
    state = rules.initial_state_with({"first": "random", "time_limit": 30, "wall_break": True})
    assert state["first_seat"] == last
    assert state["place_order"][0] == last
    assert state["time_limit"] == 30
    expected = [last, 0, 0, last] if n == 2 else [(last + i) % n for i in range(n)]
    assert state["place_order"][: len(expected)] == expected


def test_play_starts_with_first_player() -> None:
    state = rules3.initial_state_with({"first": "host", "time_limit": 0, "wall_break": True})
    state["first_seat"] = 2
    state["place_order"] = [2, 0, 1, 1, 0, 2]
    seat = 2
    for x, y in [(0, 0), (6, 0), (0, 6), (6, 6), (3, 0), (3, 6)]:
        result = play(rules3, state, seat, {"type": "place", "x": x, "y": y})
        state, seat = result.state, result.next_seat
    assert state["phase"] == "play"
    assert seat == 2


def test_wall_break_can_be_turned_off() -> None:
    state = rules2.initial_state_with({"first": "host", "time_limit": 0, "wall_break": False})
    for seat, (x, y) in zip([0, 1, 1, 0], [(3, 3), (0, 0), (6, 6), (6, 0)], strict=True):
        state = play(rules2, state, seat, {"type": "place", "x": x, "y": y}).state
    set_wall(state, (3, 3), "R", True)
    move = {
        "type": "move",
        "from": [3, 3],
        "to": [3, 3],
        "wall": "U",
        "break": {"x": 3, "y": 3, "dir": "R"},
    }
    assert "쓰지 않는 방" in (rules2.validate_move(state, 0, move) or "")


@pytest.mark.parametrize("rules", [rules2, rules3, rules4], ids=["2인", "3인", "4인"])
def test_auto_move_is_always_legal(rules: WallGoRules) -> None:
    rng = random.Random(3)
    for _ in range(10):
        state, seat = rules.initial_state(), 0
        for _ in range(500):
            move = rules.auto_move(state, seat, rng)
            result = play(rules, state, seat, move)
            if result.finished:
                break
            state, seat = result.state, result.next_seat
        assert result.finished
