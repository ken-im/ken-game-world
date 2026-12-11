from __future__ import annotations

import subprocess
import sys

import pytest

from kgw.games.registry import GAMES


@pytest.mark.parametrize(
    "module",
    [
        "kgw.games.registry",
        "kgw.services.auth",
        "kgw.services.room_service",
        "kgw.services.game_service",
    ],
)
def test_streamlit_is_not_loaded(module: str) -> None:
    code = f"import sys, {module}; sys.exit('streamlit' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


@pytest.mark.parametrize("game_key", GAMES)
def test_game_definition_is_consistent(game_key: str) -> None:
    rules = GAMES[game_key].rules
    assert rules.game_key == game_key
    assert 1 <= rules.min_players <= rules.max_players == len(rules.seat_labels)
