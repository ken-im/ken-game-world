from __future__ import annotations

import pytest

from kgw.db.models import RoomStatus
from kgw.views import polling


@pytest.mark.parametrize(
    ("screen", "interval", "idle_limit"),
    [
        (polling.LOBBY, 10, 5 * 60),
        (RoomStatus.WAITING, 2, 10 * 60),
        (RoomStatus.PLAYING, 2, 15 * 60),
        (RoomStatus.FINISHED, 5, 2 * 60),
        ("PLAYING", 2, 15 * 60),  # DB에서 읽은 문자열
    ],
)
def test_polling_stops_when_idle(screen: str, interval: int, idle_limit: int) -> None:
    assert polling.interval_for(screen, 0) == interval
    assert polling.interval_for(screen, idle_limit - 1) == interval
    assert polling.interval_for(screen, idle_limit) is None
    assert polling.is_idle(screen, idle_limit)
