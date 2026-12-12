"""실제 앱을 브라우저 없이 실행해 화면 흐름을 확인한다."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from kgw.services import game_service, room_service

MakeUser = Callable[..., int]
APP_PATH = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")


@pytest.fixture
def app(db: None) -> AppTest:
    return AppTest.from_file(APP_PATH, default_timeout=30).run()


def click(app: AppTest, label: str) -> None:
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def texts(app: AppTest) -> list[str]:
    return [e.value for e in (*app.info, *app.success, *app.error, *app.warning, *app.markdown)]


def login(app: AppTest, login_id: str, password: str = "pw") -> None:
    app.text_input[0].set_value(login_id)
    app.text_input[1].set_value(password)
    click(app, "로그인")


def test_wrong_password_stays_on_login(app: AppTest, make_user: MakeUser) -> None:
    make_user("alice")
    login(app, "alice", "wrong")
    assert "아이디 또는 비밀번호가 올바르지 않습니다." in texts(app)
    assert not any(b.label == "로그아웃" for b in app.button)


def test_undo_request_is_shown_and_accepted(app: AppTest, make_user: MakeUser) -> None:
    alice, bob = make_user("alice"), make_user("bob")
    login(app, "alice")
    click(app, "입장")
    assert any(radio.label == "착수 시간 제한" for radio in app.radio)
    click(app, "방 만들기")

    active = room_service.find_active_room(alice)
    assert active is not None
    room_service.join_room(bob, active.room_id)
    snapshot = room_service.get_snapshot(active.room_id)
    assert snapshot is not None
    game_service.make_move(alice, active.room_id, {"x": 7, "y": 7}, snapshot.version)
    app.run()
    assert "상대 차례입니다." in texts(app)
    click(app, "무르기 요청")
    assert "무르기를 요청했습니다. 상대의 수락을 기다리고 있습니다." in texts(app)

    game_service.resolve_undo(bob, active.room_id, True)
    app.run()
    assert "내 차례입니다." in texts(app)
    done = room_service.get_snapshot(active.room_id)
    assert done is not None
    assert done.move_count == 0
    assert done.state["board"][7][7] is None


def test_wallgo_player_count_is_chosen_when_creating_a_room(
    app: AppTest, make_user: MakeUser
) -> None:
    alice = make_user("alice")
    login(app, "alice")
    click(app, "입장")
    game = next(radio for radio in app.radio if radio.label == "게임 선택")
    assert list(game.options) == ["오목", "벽바둑 Ⅱ", "HIT/STAY"]
    game.set_value("벽바둑 Ⅱ").run()

    players = next(radio for radio in app.radio if radio.label == "인원")
    assert list(players.options) == ["2인", "3인", "4인"]
    players.set_value(3)
    click(app, "방 만들기")
    assert "다른 플레이어를 기다리고 있습니다 (1/3명). 모두 들어오면 시작합니다." in texts(app)

    active = room_service.find_active_room(alice)
    assert active is not None
    assert active.game_key == "wallgo3"


def test_hitstay_room_with_minus3_deck(app: AppTest, make_user: MakeUser) -> None:
    alice, bob = make_user("alice"), make_user("bob")
    login(app, "alice")
    click(app, "입장")
    game = next(radio for radio in app.radio if radio.label == "게임 선택")
    game.set_value("HIT/STAY").run()
    players = next(radio for radio in app.radio if radio.label == "인원")
    assert list(players.options) == ["2인", "3인", "4인", "5인", "6인"]
    deck = next(radio for radio in app.radio if radio.label == "덱 구성")
    deck.set_value("minus3")
    click(app, "방 만들기")

    active = room_service.find_active_room(alice)
    assert active is not None
    assert (active.game_key, active.options["deck"]) == ("hitstay2", "minus3")
    room_service.join_room(bob, active.room_id)
    app.run()
    assert "모두 함께 고르는 차례입니다. 내 선택을 기다리고 있습니다." in texts(app)
    assert any("1라운드" in text for text in texts(app))

    snapshot = room_service.get_snapshot(active.room_id)
    assert snapshot is not None
    game_service.make_move(alice, active.room_id, {"type": "reveal", "card": 0}, 0)
    app.run()
    assert "다른 플레이어가 고르는 중입니다 (1/2명 완료)." in texts(app)
    game_service.make_move(bob, active.room_id, {"type": "reveal", "card": 1}, 0)
    app.run()
    lead = room_service.get_snapshot(active.room_id).state["lead_seat"]  # type: ignore[union-attr]
    expected = "내 차례입니다." if lead == 0 else "상대 차례입니다."
    assert expected in texts(app)


def test_full_flow(app: AppTest, make_user: MakeUser) -> None:
    alice, bob = make_user("alice", "앨리스"), make_user("bob", "밥")

    login(app, "alice")
    assert app.text_input[0].value == "앨리스"  # 직전 별칭이 기본값
    click(app, "입장")

    click(app, "방 만들기")
    assert "상대가 들어오기를 기다리고 있습니다." in texts(app)

    active = room_service.find_active_room(alice)
    assert active is not None
    room_service.join_room(bob, active.room_id)
    app.run()
    assert "내 차례입니다." in texts(app)

    game_service.resign(bob, active.room_id)
    app.run()
    assert "흑 승리 (기권) — 이겼습니다! 🎉" in texts(app)

    click(app, "재대국 요청")
    room_service.request_rematch(bob, active.room_id)
    app.run()
    assert "상대 차례입니다." in texts(app)  # 흑백이 바뀌어 상대가 먼저 둔다

    click(app, "기권")
    click(app, "기권하기")
    assert "흑 승리 (기권) — 졌습니다." in texts(app)
    click(app, "로비로")
    assert any(b.label == "방 만들기" for b in app.button)

    click(app, "로그아웃")
    assert any(b.label == "로그인" for b in app.button)
