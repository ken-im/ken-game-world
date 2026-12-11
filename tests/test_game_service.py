from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, text

from kgw.db.database import session_scope
from kgw.db.models import GameMove, GameRoom
from kgw.errors import GameError
from kgw.services import game_service, room_service
from kgw.services.room_service import RoomSnapshot

MakeUser = Callable[..., int]


class Game:
    """앨리스(흑)와 밥(백)의 대국."""

    def __init__(self, make_user: MakeUser) -> None:
        self.alice, self.bob = make_user("alice"), make_user("bob")
        self.carol = make_user("carol")
        self.room_id = room_service.create_room(self.alice, "omok", "")
        room_service.join_room(self.bob, self.room_id)

    def snapshot(self) -> RoomSnapshot:
        result = room_service.get_snapshot(self.room_id)
        assert result is not None
        return result

    def move(self, user_id: int, x: int, y: int, version: int | None = None) -> None:
        seen = self.snapshot().version if version is None else version
        game_service.make_move(user_id, self.room_id, {"x": x, "y": y}, seen)

    def pass_time(self, user_id: int, column: str, seconds: int) -> None:
        with session_scope() as session:
            session.execute(
                text(
                    f"UPDATE room_player SET {column} = now() - make_interval(secs => :s)"
                    " WHERE room_id = :r AND user_id = :u"
                ),
                {"s": seconds, "r": self.room_id, "u": user_id},
            )


@pytest.fixture
def game(make_user: MakeUser) -> Game:
    return Game(make_user)


def test_moves_are_applied_and_recorded(game: Game) -> None:
    game.move(game.alice, 7, 7)
    game.move(game.bob, 8, 8)
    snapshot = game.snapshot()
    assert snapshot.state["board"][7][7] == 0
    assert snapshot.state["board"][8][8] == 1
    assert snapshot.state["last_move"] == {"x": 8, "y": 8}
    assert snapshot.state["last_seat"] == 1
    assert (snapshot.current_seat, snapshot.move_count) == (0, 2)
    with session_scope() as session:
        moves = session.scalars(select(GameMove).order_by(GameMove.move_no)).all()
    assert [(m.move_no, m.seat, m.payload) for m in moves] == [
        (1, 0, {"x": 7, "y": 7}),
        (2, 1, {"x": 8, "y": 8}),
    ]


def test_rejected_moves_change_nothing(game: Game) -> None:
    game.move(game.alice, 7, 7)
    before = game.snapshot()
    with pytest.raises(GameError, match="상대 차례"):
        game.move(game.alice, 0, 0)
    with pytest.raises(GameError, match="이미 돌이"):
        game.move(game.bob, 7, 7)
    with pytest.raises(GameError, match="보드 밖"):
        game.move(game.bob, 15, 0)
    with pytest.raises(GameError, match="화면을 갱신"):
        game.move(game.bob, 0, 0, version=before.version - 1)
    with pytest.raises(GameError, match="참가자"):
        game.move(game.carol, 0, 0)
    assert game.snapshot() == before


@pytest.mark.parametrize("_", range(5))
def test_only_one_of_simultaneous_moves_succeeds(game: Game, _: int) -> None:
    version = game.snapshot().version

    def try_move(x: int) -> bool:
        try:
            game.move(game.alice, x, 0, version)
        except GameError:
            return False
        return True

    with ThreadPoolExecutor(5) as pool:
        assert sum(pool.map(try_move, range(5))) == 1
    snapshot = game.snapshot()
    assert snapshot.move_count == 1
    assert sum(cell is not None for row in snapshot.state["board"] for cell in row) == 1


def test_five_in_a_row_finishes_game(game: Game) -> None:
    for i in range(4):
        game.move(game.alice, i, i)
        game.move(game.bob, i, 10)
    game.move(game.alice, 4, 4)
    snapshot = game.snapshot()
    assert snapshot.status == "FINISHED"
    assert (snapshot.winner_seat, snapshot.result_reason) == (0, "FIVE_IN_A_ROW")
    assert snapshot.current_seat is None
    with pytest.raises(GameError, match="진행 중인 대국이 아닙니다"):
        game.move(game.bob, 14, 14)
    assert room_service.find_active_room(game.alice) is None


@pytest.mark.parametrize(("loser", "winner_seat"), [("alice", 1), ("bob", 0)])
def test_resign(game: Game, loser: str, winner_seat: int) -> None:
    version = game.snapshot().version
    game_service.resign(getattr(game, loser), game.room_id)
    snapshot = game.snapshot()
    assert (snapshot.winner_seat, snapshot.result_reason) == (winner_seat, "RESIGN")
    assert snapshot.version > version
    with pytest.raises(GameError):
        game_service.resign(game.alice, game.room_id)


def test_outsider_cannot_resign(game: Game) -> None:
    with pytest.raises(GameError):
        game_service.resign(game.carol, game.room_id)


def test_claim_win(game: Game) -> None:
    game.pass_time(game.alice, "present_since", 310)
    game.pass_time(game.bob, "last_seen_at", 310)
    poll = room_service.poll(game.room_id, game.alice, True)
    assert poll.seconds_until_claim <= 0
    game_service.claim_win(game.alice, game.room_id)
    snapshot = game.snapshot()
    assert (snapshot.winner_seat, snapshot.result_reason) == (0, "OPPONENT_LEFT")


def test_claim_win_is_refused_before_five_minutes(game: Game) -> None:
    game.pass_time(game.alice, "present_since", 310)
    game.pass_time(game.bob, "last_seen_at", 290)
    with pytest.raises(GameError):
        game_service.claim_win(game.alice, game.room_id)
    assert game.snapshot().status == "PLAYING"


def test_claim_win_is_refused_right_after_returning(game: Game) -> None:
    """앱 재시작 등으로 둘 다 끊겼을 때 먼저 돌아온 사람이 바로 이길 수 없다."""
    for user_id in (game.alice, game.bob):
        game.pass_time(user_id, "present_since", 2000)
        game.pass_time(user_id, "last_seen_at", 1000)
    with pytest.raises(GameError):
        game_service.claim_win(game.alice, game.room_id)
    poll = room_service.poll(game.room_id, game.alice, True)
    assert poll.opponent_disconnected
    assert poll.seconds_until_claim > 290
    with pytest.raises(GameError):
        game_service.claim_win(game.alice, game.room_id)


def test_claim_win_by_absent_player_is_refused(game: Game) -> None:
    game.pass_time(game.alice, "last_seen_at", 310)
    game.pass_time(game.bob, "present_since", 310)
    with pytest.raises(GameError):
        game_service.claim_win(game.alice, game.room_id)


# --- 3인 이상 게임 (벽바둑 Ⅱ 3인전): 빠진 사람만 빼고 계속한다 --------------------------------


class ThreePlayerGame(Game):
    """앨리스(0)·밥(1)·캐럴(2)의 벽바둑 Ⅱ 3인전."""

    def __init__(self, make_user: MakeUser) -> None:
        self.alice, self.bob = make_user("alice"), make_user("bob")
        self.carol = make_user("carol")
        options = {"first": "host", "time_limit": 0, "wall_break": True}
        self.room_id = room_service.create_room(self.alice, "wallgo3", "", options)
        room_service.join_room(self.bob, self.room_id)
        room_service.join_room(self.carol, self.room_id)

    def place(self, user_id: int, x: int, y: int) -> None:
        game_service.make_move(
            user_id, self.room_id, {"type": "place", "x": x, "y": y}, self.snapshot().version
        )


@pytest.fixture
def trio(make_user: MakeUser) -> ThreePlayerGame:
    return ThreePlayerGame(make_user)


def test_three_player_game_starts_when_full(trio: ThreePlayerGame) -> None:
    snapshot = trio.snapshot()
    assert snapshot.status == "PLAYING"
    assert snapshot.current_seat == 0
    trio.place(trio.alice, 0, 0)
    assert trio.snapshot().current_seat == 1


def test_three_player_resign_removes_only_that_player(trio: ThreePlayerGame) -> None:
    trio.place(trio.alice, 0, 0)
    game_service.resign(trio.bob, trio.room_id)
    snapshot = trio.snapshot()
    assert snapshot.status == "PLAYING"
    assert snapshot.state["out"] == [1]
    assert snapshot.current_seat == 2
    with pytest.raises(GameError, match="이미 빠진"):
        game_service.resign(trio.bob, trio.room_id)

    game_service.resign(trio.carol, trio.room_id)
    snapshot = trio.snapshot()
    assert snapshot.status == "FINISHED"
    assert snapshot.winner_seat == 0
    assert snapshot.result_reason == "LAST_PLAYER"
    assert [r["seat"] for r in snapshot.state["ranking"]] == [0, 2, 1]


def test_three_player_claim_removes_disconnected_player(trio: ThreePlayerGame) -> None:
    with pytest.raises(GameError, match="아직"):
        game_service.claim_win(trio.alice, trio.room_id)
    trio.pass_time(trio.alice, "present_since", 310)
    trio.pass_time(trio.carol, "last_seen_at", 310)
    game_service.claim_win(trio.alice, trio.room_id)
    snapshot = trio.snapshot()
    assert snapshot.status == "PLAYING"
    assert snapshot.state["out"] == [2]
    assert [p["seat"] for p in snapshot.state["pieces"]] == []


def test_two_player_resign_is_unchanged(game: Game) -> None:
    game_service.resign(game.alice, game.room_id)
    assert game.snapshot().winner_seat == 1


# --- 방 옵션과 시간 제한 (벽바둑 Ⅱ) ---------------------------------------------------------


def _expire_turn(room_id: int) -> None:
    with session_scope() as session:
        session.execute(
            text(
                "UPDATE game_room SET state = jsonb_set(state, '{turn_deadline}', '1') "
                "WHERE room_id = :r"
            ),
            {"r": room_id},
        )


def test_room_options_are_kept_and_timeout_auto_moves(make_user: MakeUser) -> None:
    alice, bob = make_user("alice"), make_user("bob")
    options = {"time_limit": 30, "first": "host", "wall_break": False}
    room_id = room_service.create_room(alice, "wallgo2", "", options)
    room_service.join_room(bob, room_id)
    snapshot = room_service.get_snapshot(room_id)
    assert snapshot is not None
    assert snapshot.state["options"] == options
    assert snapshot.state["wall_break"] is False
    assert snapshot.state["turn_deadline"] is not None
    assert game_service.timeout_move(bob, room_id) is False  # 아직 시간이 남았다

    _expire_turn(room_id)
    assert game_service.timeout_move(bob, room_id) is True
    after = room_service.get_snapshot(room_id)
    assert after is not None
    assert after.move_count == 1
    assert after.current_seat == 1
    assert after.state["last"]["auto"] is True
    assert after.state["turn_deadline"] > snapshot.state["turn_deadline"] - 1
    assert game_service.timeout_move(bob, room_id) is False  # 같은 마감은 한 번만


def test_bad_options_fall_back_to_defaults(make_user: MakeUser) -> None:
    alice = make_user("alice")
    room_id = room_service.create_room(alice, "wallgo2", "", {"time_limit": 999, "x": 1})
    snapshot = room_service.get_snapshot(room_id)
    assert snapshot is not None
    assert snapshot.state["options"] == {"time_limit": 60, "first": "random", "wall_break": True}


def test_omok_timeout_waits_for_the_deadline(game: Game) -> None:
    snapshot = game.snapshot()
    assert snapshot.state["time_limit"] == 30
    assert snapshot.state["turn_deadline"] is not None
    assert game_service.timeout_move(game.bob, game.room_id) is False


def test_omok_timeout_is_resign(game: Game) -> None:
    _expire_turn(game.room_id)
    assert game_service.timeout_move(game.bob, game.room_id) is True
    snapshot = game.snapshot()
    assert snapshot.status == "FINISHED"
    assert (snapshot.winner_seat, snapshot.result_reason) == (1, "TIMEOUT")
    with pytest.raises(GameError, match="진행 중인"):
        game_service.timeout_move(game.alice, game.room_id)


def test_omok_timeout_after_a_move_resigns_the_player_to_move(game: Game) -> None:
    game.move(game.alice, 7, 7)
    _expire_turn(game.room_id)
    assert game_service.timeout_move(game.alice, game.room_id) is True
    assert (game.snapshot().winner_seat, game.snapshot().result_reason) == (0, "TIMEOUT")


def test_omok_time_limit_option(make_user: MakeUser) -> None:
    alice, bob = make_user("alice"), make_user("bob")
    room_id = room_service.create_room(alice, "omok", "한판", {"time_limit": 10})
    waiting = room_service.get_snapshot(room_id)
    assert waiting is not None
    assert waiting.state == {"options": {"time_limit": 10}}
    room_service.join_room(bob, room_id)
    started = room_service.get_snapshot(room_id)
    assert started is not None
    assert started.state["time_limit"] == 10
    assert started.current_seat == 0
    assert 0 < started.state["turn_deadline"] - time.time() <= 10


def test_omok_bad_time_limit_uses_default(make_user: MakeUser) -> None:
    alice = make_user("alice")
    room_id = room_service.create_room(alice, "omok", "", {"time_limit": 15, "x": 1})
    snapshot = room_service.get_snapshot(room_id)
    assert snapshot is not None
    assert snapshot.state["options"] == {"time_limit": 30}


def _set_turn_deadline(room_id: int, deadline: float) -> None:
    with session_scope() as session:
        room = session.get(GameRoom, room_id)
        assert room is not None
        room.state = {**room.state, "turn_deadline": deadline}


def test_undo_removes_only_the_last_stone(game: Game) -> None:
    game.move(game.alice, 7, 7)
    game.move(game.bob, 8, 8)
    game.move(game.alice, 7, 8)
    _set_turn_deadline(game.room_id, time.time() + 5)  # 수락하면 남은 5초가 아니라 새 차례 시간
    with pytest.raises(GameError, match="내가 둔 수"):
        game_service.request_undo(game.bob, game.room_id)
    game_service.request_undo(game.alice, game.room_id)
    paused = game.snapshot()
    assert paused.state["turn_deadline"] is None
    assert paused.state["undo_request"]["seat"] == 0
    with pytest.raises(GameError, match="무르기 요청"):
        game.move(game.bob, 0, 0)
    with pytest.raises(GameError, match="상대의 수락"):
        game_service.resolve_undo(game.alice, game.room_id, True)

    game_service.resolve_undo(game.bob, game.room_id, True)
    snapshot = game.snapshot()
    assert snapshot.move_count == 2
    assert snapshot.current_seat == 0
    assert snapshot.state["board"][7][7] == 0
    assert snapshot.state["board"][8][8] == 1
    assert snapshot.state["board"][8][7] is None
    assert snapshot.state["last_move"] == {"x": 8, "y": 8}
    assert snapshot.state["last_seat"] == 1
    assert "undo_request" not in snapshot.state
    left = snapshot.state["turn_deadline"] - time.time()
    assert 20 < left <= 30
    with session_scope() as session:
        moves = session.scalars(select(GameMove).order_by(GameMove.move_no)).all()
    assert [(m.move_no, m.seat, m.payload) for m in moves] == [
        (1, 0, {"x": 7, "y": 7}),
        (2, 1, {"x": 8, "y": 8}),
    ]
    game.move(game.alice, 7, 8)
    assert game.snapshot().state["board"][8][7] == 0


def test_undo_of_the_first_move_clears_the_board(game: Game) -> None:
    game.move(game.alice, 3, 4)
    game_service.request_undo(game.alice, game.room_id)
    version = game.snapshot().version
    game_service.request_undo(game.alice, game.room_id)
    assert game.snapshot().version == version  # 같은 요청은 한 번만
    game_service.resolve_undo(game.bob, game.room_id, True)
    snapshot = game.snapshot()
    assert snapshot.move_count == 0
    assert snapshot.current_seat == 0
    assert snapshot.state["board"][4][3] is None
    assert snapshot.state["last_move"] is None
    with pytest.raises(GameError, match="무르기 요청이 없습니다"):
        game_service.resolve_undo(game.bob, game.room_id, True)


def test_undo_reject_keeps_the_stone_and_remaining_time(game: Game) -> None:
    game.move(game.alice, 7, 7)
    deadline = time.time() + 5
    _set_turn_deadline(game.room_id, deadline)
    game_service.request_undo(game.alice, game.room_id)
    paused = game.snapshot()
    assert paused.state["turn_deadline"] is None
    assert 0 < paused.state["undo_request"]["remaining"] <= 6
    game_service.resolve_undo(game.bob, game.room_id, False)
    after = game.snapshot()
    assert "undo_request" not in after.state
    assert after.state["board"][7][7] == 0
    assert after.current_seat == 1
    assert abs(after.state["turn_deadline"] - deadline) < 3
    assert after.state["turn_deadline"] < time.time() + 15


def test_undo_can_be_cancelled_by_the_requester(game: Game) -> None:
    game.move(game.alice, 1, 1)
    game_service.request_undo(game.alice, game.room_id)
    game_service.resolve_undo(game.alice, game.room_id, False)
    snapshot = game.snapshot()
    assert "undo_request" not in snapshot.state
    assert snapshot.current_seat == 1
    game.move(game.bob, 2, 2)
    assert game.snapshot().state["board"][2][2] == 1


def test_undo_without_a_move_is_refused(game: Game) -> None:
    with pytest.raises(GameError, match="무를 수가 없습니다"):
        game_service.request_undo(game.alice, game.room_id)
    with pytest.raises(GameError, match="참가자"):
        game_service.request_undo(game.carol, game.room_id)


def test_undo_is_refused_when_the_game_is_over(game: Game) -> None:
    game.move(game.alice, 0, 0)
    game_service.resign(game.bob, game.room_id)
    with pytest.raises(GameError, match="진행 중인"):
        game_service.request_undo(game.alice, game.room_id)


def test_undo_request_does_not_stop_an_already_expired_turn(game: Game) -> None:
    game.move(game.alice, 7, 7)
    _expire_turn(game.room_id)
    with pytest.raises(GameError, match="이미 지났"):
        game_service.request_undo(game.alice, game.room_id)
    assert game_service.timeout_move(game.bob, game.room_id) is True


def test_wallgo_does_not_support_undo(trio: ThreePlayerGame) -> None:
    with pytest.raises(GameError, match="지원하지"):
        game_service.request_undo(trio.alice, trio.room_id)
