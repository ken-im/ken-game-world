"""게임 목록. 게임을 추가할 때는 `GAMES`에 한 줄을 넣는다.

화면(view)은 Streamlit에 의존하므로 필요할 때만 import한다.

V1_벽바둑 Ⅱ 2·3·4인전 추가
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from types import ModuleType

from kgw.games.base import GameRules
from kgw.games.omok.rules import OmokRules
from kgw.games.wallgo.rules import WallGoRules


@dataclass(frozen=True)
class GameEntry:
    rules: GameRules
    view_module: str  # render(snapshot, my_seat, on_move) 함수가 있는 모듈


GAMES: dict[str, GameEntry] = {
    "omok": GameEntry(rules=OmokRules(), view_module="kgw.games.omok.view"),
    **{
        f"wallgo{n}": GameEntry(rules=WallGoRules(n), view_module="kgw.games.wallgo.view")
        for n in (2, 3, 4)
    },
}


def get_rules(game_key: str) -> GameRules:
    return GAMES[game_key].rules


def load_view(game_key: str) -> ModuleType:
    return import_module(GAMES[game_key].view_module)
