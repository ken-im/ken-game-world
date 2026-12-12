"""HIT/STAY의 동시 행동, 시간 초과, 기권, 재대국 (DB 테스트)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import func, select, text

from kgw.db.database import session_scope
from kgw.db.models import GameMove
from kgw.errors import GameError
from kgw.services import game_service, room_service
from kgw.services.room_service import RoomSnapshot

MakeUser = Callable[..., int]
OPTIONS = {"time_limit": 30, "deck": "minus3"}


class Table:
    """앨리스(0)·밥(1)·캐럴(2)의 HIT/STAY 3인전."""

    def __init__(self, make_user: MakeUser, players: int = 3) -> None:
        names = ["alice", "bob", "carol"][:players]
        self.users = [make_user(name) for name in names]
        self.room_id = room_service.create_room(self.users[0], f"hitstay{players}", "", OPTIONS)
        for user_id in self.users[1:]:
            room_service.join_room(user_id, self.room_id)

    def snapshot(self) -> RoomSnapshot:
        result = room_service.get_snapshot(self.room_id)
        assert result is not None
        return result

    def move(self, seat: int, move: dict[str, object], version: int | None = None) -> None:
        seen = self.snapshot().version if version is None else version
        game_service.make_move(self.users[seat], self.room_id, move, seen)

    def reveal_all(self) -> None:
        for seat in range(len(self.users)):
            self.move(seat, {"type": "reveal", "card": 0})


@pytest.fixture
def table(make_user: MakeUser) -> Table:
    return Table(make_user)


def _expire_turn(room_id: int) -> None:
    with session_scope() as session:
        session.execute(
            text(
                "UPDATE game_room SET state = jsonb_set(state, '{turn_deadline}', '1') "
                "WHERE room_id = :r"
            ),
            {"r": room_id},
        )


def _move_count(room_id: int) -> int:
    with session_scope() as session:
        count = session.scalar(
            select(func.count()).select_from(GameMove).where(GameMove.room_id == room_id)
        )
        return int(count or 0)


def test_game_starts_with_everyone_choosing(table: Table) -> None:
    snapshot = table.snapshot()
    assert snapshot.status == "PLAYING"
    assert snapshot.current_seat is None
    assert snapshot.state["phase"] == "reveal"
    assert snapshot.state["options"] == OPTIONS
    assert snapshot.state["turn_deadline"] is not None


def test_simultaneous_choices_ignore_version(table: Table) -> None:
    seen = table.snapshot().version
    deadline = table.snapshot().state["turn_deadline"]
    table.move(2, {"type": "reveal", "card": 1}, version=seen)
    assert table.snapshot().state["turn_deadline"] == deadline  # 고르는 동안 마감은 그대로
    table.move(0, {"type": "reveal", "card": 0}, version=seen)
    with pytest.raises(GameError, match="이미"):
        table.move(0, {"type": "reveal", "card": 2}, version=seen)
    table.move(1, {"type": "reveal", "card": 2}, version=seen)
    snapshot = table.snapshot()
    assert snapshot.state["phase"] == "bet1"
    assert snapshot.current_seat == snapshot.state["lead_seat"]


def test_betting_out_of_turn_is_refused(table: Table) -> None:
    table.reveal_all()
    lead = table.snapshot().state["lead_seat"]
    with pytest.raises(GameError, match="차례"):
        table.move((lead + 1) % 3, {"type": "check"})
    table.move(lead, {"type": "raise", "amount": 2})
    with pytest.raises(GameError, match="상대가 먼저"):
        table.move((lead + 1) % 3, {"type": "call"}, version=0)


def test_timeout_while_choosing_picks_for_everyone_left(table: Table) -> None:
    table.move(1, {"type": "reveal", "card": 2})
    assert game_service.timeout_move(table.users[0], table.room_id) is False
    _expire_turn(table.room_id)
    assert game_service.timeout_move(table.users[0], table.room_id) is True
    snapshot = table.snapshot()
    assert snapshot.state["phase"] == "bet1"
    assert snapshot.state["hands"][1]["open"] == [2]
    assert _move_count(table.room_id) == 3
    assert snapshot.state["turn_deadline"] is not None


def test_timeout_while_betting_checks(table: Table) -> None:
    table.reveal_all()
    lead = table.snapshot().state["lead_seat"]
    _expire_turn(table.room_id)
    assert game_service.timeout_move(table.users[0], table.room_id) is True
    snapshot = table.snapshot()
    assert lead in snapshot.state["acted"]
    assert snapshot.current_seat == (lead + 1) % 3


def test_three_player_resign_removes_only_that_player(table: Table) -> None:
    game_service.resign(table.users[2], table.room_id)
    snapshot = table.snapshot()
    assert snapshot.status == "PLAYING"
    assert snapshot.state["out"] == [2]
    table.move(0, {"type": "reveal", "card": 0})
    table.move(1, {"type": "reveal", "card": 0})
    assert table.snapshot().state["phase"] == "bet1"


def test_two_player_resign_and_rematch_keep_options(make_user: MakeUser) -> None:
    duo = Table(make_user, players=2)
    game_service.resign(duo.users[0], duo.room_id)
    snapshot = duo.snapshot()
    assert (snapshot.status, snapshot.winner_seat) == ("FINISHED", 1)

    room_service.request_rematch(duo.users[0], duo.room_id)
    room_service.request_rematch(duo.users[1], duo.room_id)
    new_room_id = duo.snapshot().rematch_room_id
    assert new_room_id is not None
    rematch = room_service.get_snapshot(new_room_id)
    assert rematch is not None
    assert rematch.state["options"] == OPTIONS
    assert rematch.current_seat is None
