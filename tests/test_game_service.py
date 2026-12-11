from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, text

from kgw.db.database import session_scope
from kgw.db.models import GameMove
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
