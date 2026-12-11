"""오목 보드 화면.

보드를 버튼 225개로 만들면 서버가 바쁠 때 화면이 유실될 만큼 무거워서, SVG 하나로 그린다.

V2_차례 남은 시간 막대와 착수 시간 제한 표시 (벽바둑 Ⅱ와 같은 시계)
"""

from __future__ import annotations

import time
from collections.abc import Callable

import streamlit as st

from kgw.db.models import RoomStatus
from kgw.games.base import Move
from kgw.games.omok.rules import TIME_LIMITS
from kgw.services.room_service import RoomSnapshot

_BOARD_WIDTH = 640  # px
_TIME_LABELS = dict(TIME_LIMITS)

_CSS = """
.omok { font-family: "Noto Sans KR", system-ui, sans-serif; color: #2f3424; }
svg { width: 100%; display: block; background: #e6bf83; border-radius: 4px; }
.line { stroke: #7a5a2b; stroke-width: 0.03; }
.dot { fill: #7a5a2b; }
.stone0 { fill: #1a1a1a; }
.stone1 { fill: #ffffff; stroke: #777777; stroke-width: 0.03; }
.last { fill: #e02020; }
.cell { fill: transparent; cursor: pointer; }
.cell:hover { fill: rgba(255, 255, 255, 0.35); }
.cell.locked { cursor: default; }
.cell.locked:hover { fill: transparent; }
.timer { position: relative; height: 30px; border: 2px solid #2f3424; margin-bottom: 10px;
  display: flex; align-items: center; justify-content: space-between; padding: 0 10px;
  font-size: 14px; overflow: hidden; isolation: isolate; background: #f4ede2; }
.timer i { position: absolute; inset: 0 auto 0 0; background: #e6bf83; z-index: -1; }
.timer.low { background: #2f3424; color: #f4ede2; }
.timer.low i { display: none; }
.opts { font-size: 13px; color: #77705f; margin-top: 8px; }
"""

# 좌표 한 칸의 크기는 1이고, 교차점 (x, y)의 중심은 (x + 0.5, y + 0.5)이다.
# 남은 시간은 서버가 알려 준 마감까지를 화면에서만 깎는다. 기권 판정은 서버가 한다.
_JS = """
export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector(".omok");
  root.__args = { data, setTriggerValue };
  root.__end = data.seconds_left == null ? null : performance.now() + data.seconds_left * 1000;
  draw(root);
  if (root.__tick) clearInterval(root.__tick);
  root.__tick = root.__end == null ? null : setInterval(() => tick(root), 250);
}

function tick(root) {
  const el = root.querySelector(".timer");
  if (!el || root.__end == null) return;
  const limit = root.__args.data.time_limit || 1;
  const left = Math.max(0, (root.__end - performance.now()) / 1000);
  el.classList.toggle("low", left <= 10);
  el.querySelector("i").style.width = `${Math.min(100, (left / limit) * 100)}%`;
  el.querySelector("b").textContent = left > 0 ? `${Math.ceil(left)}초` : "시간 초과";
}

function draw(root) {
  const { data, setTriggerValue } = root.__args;
  const { size, board, last_move: last, version } = data;
  const locked = Boolean(data.undo_request);

  const timer = root.querySelector(".timer");
  const showTimer = data.seconds_left != null && data.time_limit;
  timer.style.display = showTimer ? "flex" : "none";
  timer.querySelector("span").textContent = data.my_turn ? "내 차례 남은 시간" : "이번 차례 남은 시간";

  const opts = root.querySelector(".opts");
  if (data.time_limit) {
    opts.style.display = "block";
    opts.textContent = `착수 시간 제한 ${data.limit_label || data.time_limit + "초"}`;
  } else {
    opts.style.display = "none";
  }

  const svg = root.querySelector("svg");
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
      const cell = add("rect", {
        x, y, width: 1, height: 1, class: locked ? "cell locked" : "cell",
      });
      if (!locked) cell.onclick = () => setTriggerValue("move", { x, y, version });
    })
  );
  tick(root);
}
"""

_board = st.components.v2.component(
    "omok_board",
    html=(
        '<div class="omok">'
        '<div class="timer" style="display:none"><i></i><span></span><b></b></div>'
        "<svg></svg><div class=\"opts\"></div></div>"
    ),
    css=_CSS,
    js=_JS,
)


def render(snapshot: RoomSnapshot, my_seat: int, on_move: Callable[[Move, int], None]) -> None:
    """보드를 그린다. 둘 수 없는 칸도 누를 수 있고, 거부 사유는 서버가 알려준다.

    누르면 `on_move(착수, 누를 때 보고 있던 version)`을 호출한다.
    """
    state = snapshot.state
    playing = snapshot.status == RoomStatus.PLAYING
    deadline = state.get("turn_deadline")
    seconds_left = max(0.0, deadline - time.time()) if deadline and playing else None
    my_turn = playing and snapshot.current_seat == my_seat
    limit = state.get("time_limit")
    key = f"omok_board_{snapshot.room_id}"

    def handle_click() -> None:
        clicked = st.session_state[key].move
        if clicked:
            on_move({"x": clicked["x"], "y": clicked["y"]}, clicked["version"])

    _board(
        key=key,
        data={
            **state,
            "version": snapshot.version,
            "my_turn": my_turn,
            "seconds_left": seconds_left,
            "limit_label": _TIME_LABELS.get(limit, ""),
        },
        width=_BOARD_WIDTH,
        on_move_change=handle_click,
    )
