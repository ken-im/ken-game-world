from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select, text

from kgw.db.database import session_scope
from kgw.db.models import GameRoom
from kgw.errors import GameError
from kgw.services import game_service, room_service
from kgw.services.room_service import ActiveRoomError, RoomSnapshot

MakeUser = Callable[..., int]


def snapshot(room_id: int) -> RoomSnapshot:
    result = room_service.get_snapshot(room_id)
    assert result is not None
    return result


def set_player(room_id: int, user_id: int, assignment: str) -> None:
    """시간 경과를 흉내 내기 위해 room_player를 직접 바꾼다."""
    with session_scope() as session:
        session.execute(
            text(f"UPDATE room_player SET {assignment} WHERE room_id = :r AND user_id = :u"),
            {"r": room_id, "u": user_id},
        )


def room_count() -> int:
    with session_scope() as session:
        return session.scalar(select(func.count()).select_from(GameRoom)) or 0


@pytest.fixture
def players(make_user: MakeUser) -> tuple[int, int]:
    return make_user("alice", "앨리스"), make_user("bob", "밥")


@pytest.fixture
def finished_room(players: tuple[int, int]) -> int:
    """앨리스가 흑, 밥이 백이었고 밥이 기권한 방."""
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "")
    room_service.join_room(bob, room_id)
    game_service.resign(bob, room_id)
    return room_id


def test_create_and_join_starts_game(players: tuple[int, int]) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "  ")
    waiting = snapshot(room_id)
    assert (waiting.status, waiting.title) == ("WAITING", "앨리스의 방")

    room_service.join_room(bob, room_id)
    playing = snapshot(room_id)
    assert playing.status == "PLAYING"
    assert playing.current_seat == 0
    assert playing.version > waiting.version
    assert playing.seat_of(alice) == 0  # 방 생성자가 흑
    assert playing.seat_of(bob) == 1
    assert playing.seat_of(999) is None
    assert playing.move_count == 0


def test_full_room_cannot_be_joined(players: tuple[int, int], make_user: MakeUser) -> None:
    alice, bob = players
    carol = make_user("carol")
    room_id = room_service.create_room(alice, "omok", "")
    room_service.join_room(bob, room_id)
    with pytest.raises(GameError):
        room_service.join_room(carol, room_id)


def test_two_users_joining_at_once(players: tuple[int, int], make_user: MakeUser) -> None:
    alice, bob = players
    carol = make_user("carol")
    room_id = room_service.create_room(alice, "omok", "")
    results = run_together(
        lambda: room_service.join_room(bob, room_id), lambda: room_service.join_room(carol, room_id)
    )
    assert sorted(results) == ["GameError", "ok"]
    assert len(snapshot(room_id).players) == 2


def test_waiting_room_list(players: tuple[int, int]) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "한판")
    rooms = room_service.list_waiting_rooms("omok")
    assert [(r.room_id, r.title, r.host_nickname) for r in rooms] == [(room_id, "한판", "앨리스")]

    # 방장이 접속해 있지 않으면 목록에서 빠지지만 방장은 돌아갈 수 있다
    set_player(room_id, alice, "last_seen_at = now() - interval '100 seconds'")
    assert room_service.list_waiting_rooms("omok") == []
    active = room_service.find_active_room(alice)
    assert active is not None and active.room_id == room_id

    set_player(room_id, alice, "last_seen_at = now()")
    room_service.join_room(bob, room_id)
    assert room_service.list_waiting_rooms("omok") == []


def test_leaving_waiting_room_closes_it(players: tuple[int, int]) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "")
    with pytest.raises(GameError):
        room_service.leave_waiting_room(bob, room_id)
    room_service.leave_waiting_room(alice, room_id)
    assert snapshot(room_id).status == "ABORTED"
    assert room_service.find_active_room(alice) is None
    with pytest.raises(GameError):
        room_service.join_room(bob, room_id)


def test_one_room_per_user(players: tuple[int, int]) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "")
    with pytest.raises(ActiveRoomError):
        room_service.create_room(alice, "omok", "")
    with pytest.raises(ActiveRoomError):
        room_service.join_room(alice, room_id)

    other = room_service.create_room(bob, "omok", "")
    with pytest.raises(ActiveRoomError):
        room_service.join_room(alice, other)


def test_one_room_per_user_with_two_tabs(players: tuple[int, int]) -> None:
    alice, _ = players
    results = run_together(*[lambda: room_service.create_room(alice, "omok", "")] * 4)
    assert sorted(results) == ["ActiveRoomError"] * 3 + ["ok"]
    assert room_count() == 1


def test_same_nickname_shows_login_id(make_user: MakeUser) -> None:
    alice, bob = make_user("alice", "켄"), make_user("bob", "켄")
    room_id = room_service.create_room(alice, "omok", "")
    assert [p.display_name for p in snapshot(room_id).players] == ["켄"]
    room_service.join_room(bob, room_id)
    assert [p.display_name for p in snapshot(room_id).players] == ["켄(alice)", "켄(bob)"]


def test_presence(players: tuple[int, int]) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "")
    assert not room_service.poll(room_id, alice, True).opponent_disconnected  # 상대가 아직 없음
    room_service.join_room(bob, room_id)
    assert not room_service.poll(room_id, alice, True).opponent_disconnected

    set_player(room_id, bob, "last_seen_at = now() - interval '100 seconds'")
    assert room_service.poll(room_id, alice, True).opponent_disconnected
    room_service.poll(room_id, bob, False)
    assert room_service.poll(room_id, alice, True).opponent_disconnected
    room_service.poll(room_id, bob, True)
    assert not room_service.poll(room_id, alice, True).opponent_disconnected


def test_rematch_swaps_seats(players: tuple[int, int], finished_room: int) -> None:
    alice, bob = players
    before = snapshot(finished_room).version
    room_service.request_rematch(alice, finished_room)
    requested = snapshot(finished_room)
    assert requested.version > before
    assert requested.rematch_room_id is None
    assert {p.user_id: p.rematch_requested for p in requested.players} == {alice: True, bob: False}

    room_service.request_rematch(bob, finished_room)
    accepted = snapshot(finished_room)
    assert accepted.rematch_room_id is not None
    assert accepted.version > requested.version

    new = snapshot(accepted.rematch_room_id)
    assert new.status == "PLAYING"
    assert new.move_count == 0
    assert (new.seat_of(bob), new.seat_of(alice)) == (0, 1)
    game_service.make_move(bob, new.room_id, {"x": 7, "y": 7}, new.version)


def test_rematch_requested_twice_by_same_user_does_not_start(
    players: tuple[int, int], finished_room: int
) -> None:
    alice, _ = players
    room_service.request_rematch(alice, finished_room)
    room_service.request_rematch(alice, finished_room)
    assert snapshot(finished_room).rematch_room_id is None


@pytest.mark.parametrize("_", range(5))
def test_rematch_requested_at_once_creates_one_room(
    players: tuple[int, int], finished_room: int, _: int
) -> None:
    alice, bob = players
    results = run_together(
        lambda: room_service.request_rematch(alice, finished_room),
        lambda: room_service.request_rematch(bob, finished_room),
    )
    assert results == ["ok", "ok"]
    assert snapshot(finished_room).rematch_room_id is not None
    assert room_count() == 2


def test_rematch_can_be_cancelled(players: tuple[int, int], finished_room: int) -> None:
    alice, bob = players
    room_service.request_rematch(alice, finished_room)
    room_service.cancel_rematch(alice, finished_room)
    room_service.request_rematch(bob, finished_room)
    assert snapshot(finished_room).rematch_room_id is None


def test_rematch_request_expires(players: tuple[int, int], finished_room: int) -> None:
    alice, bob = players
    room_service.request_rematch(alice, finished_room)
    set_player(finished_room, alice, "rematch_requested_at = now() - interval '130 seconds'")
    assert not any(p.rematch_requested for p in snapshot(finished_room).players)
    room_service.request_rematch(bob, finished_room)
    assert snapshot(finished_room).rematch_room_id is None


def test_rematch_is_refused_when_opponent_is_in_another_room(
    players: tuple[int, int], finished_room: int
) -> None:
    alice, bob = players
    room_service.request_rematch(alice, finished_room)
    room_service.create_room(alice, "omok", "")
    with pytest.raises(GameError, match="상대가 다른 방"):
        room_service.request_rematch(bob, finished_room)
    assert snapshot(finished_room).rematch_room_id is None


def test_rematch_is_only_for_finished_players(
    players: tuple[int, int], make_user: MakeUser
) -> None:
    alice, bob = players
    room_id = room_service.create_room(alice, "omok", "")
    room_service.join_room(bob, room_id)
    with pytest.raises(GameError):
        room_service.request_rematch(alice, room_id)
    game_service.resign(alice, room_id)
    with pytest.raises(GameError):
        room_service.request_rematch(make_user("carol"), room_id)


def run_together(*actions: Callable[[], object]) -> list[str]:
    """동시에 실행하고 각각의 결과("ok" 또는 예외 이름)를 반환한다."""

    def outcome(action: Callable[[], object]) -> str:
        try:
            action()
        except GameError as error:
            return type(error).__name__
        return "ok"

    with ThreadPoolExecutor(len(actions)) as pool:
        return list(pool.map(outcome, actions))
