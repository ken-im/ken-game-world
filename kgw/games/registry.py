"""게임 목록. 게임을 추가할 때는 `GAMES`에 한 줄을 넣는다.

화면(view)은 Streamlit에 의존하므로 필요할 때만 import한다.

V1_벽바둑 Ⅱ 2·3·4인전 추가
V2_로비 선택은 오목·벽바둑 Ⅱ. 인원수는 방을 만들 때 고르고 실제 규칙은 wallgo2·3·4를 쓴다.
V3_HIT/STAY 2~6인 추가 (hitstay2~6)
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from types import ModuleType

from kgw.games.base import GameRules
from kgw.games.hitstay.rules import HitStayRules
from kgw.games.omok.rules import OmokRules
from kgw.games.wallgo.rules import WallGoRules


@dataclass(frozen=True)
class GameEntry:
    rules: GameRules
    view_module: str  # render(snapshot, my_seat, on_move) 함수가 있는 모듈


@dataclass(frozen=True)
class LobbyChoice:
    """로비의 게임 선택 하나. `game_keys`는 이 선택에서 만들고 볼 수 있는 방이다."""

    key: str
    label: str
    game_keys: tuple[str, ...]


GAMES: dict[str, GameEntry] = {
    "omok": GameEntry(rules=OmokRules(), view_module="kgw.games.omok.view"),
    **{
        f"wallgo{n}": GameEntry(rules=WallGoRules(n), view_module="kgw.games.wallgo.view")
        for n in (2, 3, 4)
    },
    **{
        f"hitstay{n}": GameEntry(rules=HitStayRules(n), view_module="kgw.games.hitstay.view")
        for n in range(2, 7)
    },
}

LOBBY: tuple[LobbyChoice, ...] = (
    LobbyChoice("omok", "오목", ("omok",)),
    LobbyChoice("wallgo", "벽바둑 Ⅱ", ("wallgo2", "wallgo3", "wallgo4")),
    LobbyChoice("hitstay", "HIT/STAY", tuple(f"hitstay{n}" for n in range(2, 7))),
)


def lobby_choice(key: str) -> LobbyChoice:
    return next(choice for choice in LOBBY if choice.key == key)


def get_rules(game_key: str) -> GameRules:
    return GAMES[game_key].rules


def load_view(game_key: str) -> ModuleType:
    return import_module(GAMES[game_key].view_module)
