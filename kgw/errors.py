"""사용자에게 그대로 보여줄 수 있는 오류."""

from __future__ import annotations


class GameError(Exception):
    """메시지를 화면에 표시하는 업무 오류."""
