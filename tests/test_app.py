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
