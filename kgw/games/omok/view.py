"""오목 보드 화면.

보드를 버튼 225개로 만들면 서버가 바쁠 때 화면이 유실될 만큼 무거워서, SVG 하나로 그린다.
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from kgw.games.base import Move
from kgw.services.room_service import RoomSnapshot

_BOARD_WIDTH = 640  # px

_CSS = """
svg { width: 100%; display: block; background: #e6bf83; border-radius: 4px; }
.line { stroke: #7a5a2b; stroke-width: 0.03; }
.dot { fill: #7a5a2b; }
.stone0 { fill: #1a1a1a; }
.stone1 { fill: #ffffff; stroke: #777777; stroke-width: 0.03; }
.last { fill: #e02020; }
.cell { fill: transparent; cursor: pointer; }
.cell:hover { fill: rgba(255, 255, 255, 0.35); }
"""

# 좌표 한 칸의 크기는 1이고, 교차점 (x, y)의 중심은 (x + 0.5, y + 0.5)이다
_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const { size, board, last_move: last, version } = data;
  const svg = parentElement.querySelector("svg");
  svg.setAttribute("viewBox", `0 0 ${size} ${size}`);

  const add = (name, attributes) => {
    const element = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
    svg.appendChild(element);
    return element;
  };
  const circle = (x, y, r, className) =>
    add("circle", { cx: x + 0.5, cy: y + 0.5, r, class: className });

  svg.replaceChildren();
  for (let i = 0; i < size; i++) {
    add("line", { x1: 0.5, x2: size - 0.5, y1: i + 0.5, y2: i + 0.5, class: "line" });
    add("line", { y1: 0.5, y2: size - 0.5, x1: i + 0.5, x2: i + 0.5, class: "line" });
  }
  const middle = (size - 1) / 2;
  for (const x of [3, middle, size - 4])
    for (const y of [3, middle, size - 4]) circle(x, y, 0.1, "dot");

  board.forEach((row, y) =>
    row.forEach((seat, x) => {
      if (seat !== null) circle(x, y, 0.43, `stone${seat}`);
      if (last && last.x === x && last.y === y) circle(x, y, 0.13, "last");
      const cell = add("rect", { x, y, width: 1, height: 1, class: "cell" });
      cell.dataset.pos = `${x},${y}`;
      cell.dataset.seat = seat === null ? "" : seat;
      cell.onclick = () => setTriggerValue("move", { x, y, version });
    })
  );
}
"""

_board = st.components.v2.component("omok_board", html="<svg></svg>", css=_CSS, js=_JS)


def render(snapshot: RoomSnapshot, my_seat: int, on_move: Callable[[Move, int], None]) -> None:
    """보드를 그린다. 둘 수 없는 칸도 누를 수 있고, 거부 사유는 서버가 알려준다.

    누르면 `on_move(착수, 누를 때 보고 있던 version)`을 호출한다.
    """
    key = f"omok_board_{snapshot.room_id}"

    def handle_click() -> None:
        clicked = st.session_state[key].move
        if clicked:
            on_move({"x": clicked["x"], "y": clicked["y"]}, clicked["version"])

    _board(
        key=key,
        data={**snapshot.state, "version": snapshot.version},
        width=_BOARD_WIDTH,
        on_move_change=handle_click,
    )
