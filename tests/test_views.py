from __future__ import annotations

import pytest

from kgw.views.common import escape


@pytest.mark.parametrize("value", ["![x](http://a)", ":red[x]", "**굵게**", "$x$", "<b>"])
def test_markdown_is_escaped(value: str) -> None:
    escaped = escape(value)
    assert escaped.replace("\\", "") == value
    for char in "*[]()$<>:":
        assert escaped.count(char) == escaped.count("\\" + char)


def test_plain_text_is_unchanged() -> None:
    assert escape("켄의 방 1") == "켄의 방 1"
