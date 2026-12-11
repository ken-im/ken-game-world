"""벽바둑 Ⅱ 판 화면.

V1_벽바둑 Ⅱ 판 화면 최초 작성: 원목 베이지 판·분홍/초록/노랑/하늘 진영, 말 고르기→이동→벽 세우기,
벽 부수기, 영역 칠하기, 점수 타일, 끝난 뒤 전체 순위
V2_차례 남은 시간 막대, 방 옵션 표시, 벽 부수기를 끈 방에서는 버튼 숨김

한 차례의 고르기·이동·벽 선택은 화면 안에서만 진행하고, 벽을 고르는 순간 한 수로 묶어
서버에 보낸다. 규칙 검사는 서버가 다시 한다.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import streamlit as st

from kgw.db.models import RoomStatus
from kgw.games.base import Move
from kgw.games.registry import get_rules
from kgw.services.room_service import RoomSnapshot

_BOARD_WIDTH = 640  # px

_CSS = """
.wg { --paper:#f4ede2; --ink:#2f3424; --mute:#77705f; --board:#dbc6a5; --edge:#e2c46e;
  --tone:#ecdfc8; --hover:#f4ead8;
  --p0:#f6d0ca; --s0:#a96f6a; --t0:#e3aaa6; --h0:#c47a74;
  --p1:#5b7837; --s1:#f6efe2; --t1:#76874c; --h1:#4f6a2e;
  --p2:#f2c94c; --s2:#866619; --t2:#efd27c; --h2:#c9961c;
  --p3:#b7d2e0; --s3:#466577; --t3:#a9c3d1; --h3:#4f7488; }
.wg { font-family: "Noto Sans KR", system-ui, sans-serif; color: var(--ink); }
.top { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:10px; }
.tile { display:flex; align-items:center; gap:6px; padding:4px 10px; border:2px solid var(--ink);
  background:var(--paper); font-size:14px; white-space:nowrap; }
.tile.on { background:var(--ink); color:var(--paper); }
.tile.out { opacity:.4; text-decoration:line-through; }
.tile b { font-size:18px; }
.tile svg { width:18px; height:18px; }
.frame { background:var(--board); border:4px solid var(--edge); outline:2px solid var(--ink);
  padding:12px; }
.board { display:grid; aspect-ratio:1; width:100%; }
.c { aspect-ratio:1; background:var(--tone); border-radius:2px; display:grid; place-items:center;
  position:relative; }
.c.o0 { background:var(--t0); } .c.o1 { background:var(--t1); }
.c.o2 { background:var(--t2); } .c.o3 { background:var(--t3); }
.c.pl { cursor:pointer; } .c.pl:hover { background:var(--hover); }
.c.go { cursor:pointer; background:var(--paper); }
.c.go::after { content:""; width:18%; height:18%; border:2px solid var(--ink); border-radius:50%; }
.c.go:hover::after { background:var(--ink); }
.c.last { box-shadow: inset 0 0 0 3px var(--ink); }
.pc { width:64%; height:64%; display:block; }
.pc.can { cursor:pointer; }
.pc.sel { outline:2px solid var(--ink); outline-offset:4px; }
.w { background:transparent; }
.w.on { background:var(--ink); }
.w.lastw { background:var(--hv-last, var(--ink)); }
.w.mine { cursor:pointer; background:repeating-linear-gradient(45deg,var(--ink) 0 2px,transparent 2px 5px); }
.w.mine:hover { background:var(--hv, var(--ink)); }
.w.brk { cursor:pointer; background:repeating-linear-gradient(90deg,var(--ink) 0 4px,transparent 4px 7px); }
.w.brk.v { background:repeating-linear-gradient(0deg,var(--ink) 0 4px,transparent 4px 7px); }
.bar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:10px; }
.hint { font-size:14px; color:var(--mute); flex:1 1 220px; }
.wg button { font:inherit; color:var(--ink); background:var(--paper); border:2px solid var(--ink);
  padding:6px 12px; cursor:pointer; min-height:38px; }
.wg button.on { background:var(--ink); color:var(--paper); }
.wg button:disabled { opacity:.35; cursor:not-allowed; }
.timer { position:relative; height:30px; border:2px solid var(--ink); margin-bottom:10px;
  display:flex; align-items:center; justify-content:space-between; padding:0 10px; font-size:14px;
  overflow:hidden; isolation:isolate; }
.timer i { position:absolute; inset:0 auto 0 0; background:var(--t0); z-index:-1; }
.timer.low { background:var(--ink); color:var(--paper); }
.timer.low i { display:none; }
.opts { font-size:13px; color:var(--mute); margin-top:8px; }
.rank { margin-top:12px; border:2px solid var(--ink); }
.rank div { display:flex; justify-content:space-between; gap:8px; padding:8px 12px;
  border-top:1px solid #d9cdb6; font-size:15px; }
.rank div:first-child { border-top:0; }
.rank div.me { font-weight:700; }
"""

_JS = """
const DIRS = { U: [0, -1], D: [0, 1], L: [-1, 0], R: [1, 0] };
const PERP = { U: ["L", "R"], D: ["L", "R"], L: ["U", "D"], R: ["U", "D"] };
const DN = { U: "위", D: "아래", L: "왼쪽", R: "오른쪽" };

function icon(seat, kind, cls = "") {
  const fill = `var(--p${seat})`, stroke = `var(--s${seat})`;
  let shape;
  if (kind === "circle") shape = `<circle cx="12" cy="12" r="8.8"`;
  else if (kind === "square") shape = `<rect x="3.5" y="3.5" width="17" height="17" rx="2"`;
  else shape = `<path d="M3.5 21V10.2L12 3l8.5 7.2V21z" stroke-linejoin="round"`;
  return `<svg class="${cls}" viewBox="0 0 24 24">${shape} fill="${fill}" stroke="${stroke}" stroke-width="2"/></svg>`;
}

const fresh = (version) => ({ version, step: "pick", sel: null, dest: null, brk: null, brkMode: false });

export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector(".wg");
  root.__args = { data, setTriggerValue };
  if (!root.__ui || root.__ui.version !== data.version) root.__ui = fresh(data.version);
  root.__end = data.seconds_left == null ? null : performance.now() + data.seconds_left * 1000;
  draw(root);
  if (root.__tick) clearInterval(root.__tick);
  root.__tick = root.__end == null ? null : setInterval(() => tick(root), 250);
}

function tick(root) {
  const el = root.querySelector(".timer");
  if (!el || root.__end == null) return;
  const limit = root.__args.data.state.time_limit;
  const left = Math.max(0, (root.__end - performance.now()) / 1000);
  el.classList.toggle("low", left <= 10);
  el.querySelector("i").style.width = `${Math.min(100, (left / limit) * 100)}%`;
  el.querySelector("b").textContent = left > 0 ? `${Math.ceil(left)}초` : "시간 초과";
}

function draw(root) {
  const { data, setTriggerValue } = root.__args;
  const { state, version, my_seat: me, my_turn: myTurn, labels, names } = data;
  const N = state.size;
  const ui = root.__ui;

  // 화면 안에서만 쓰는 작업용 상태: 부순 벽과 옮긴 말을 미리 반영한다
  const wr = state.walls_right.map((row) => row.slice());
  const wd = state.walls_down.map((row) => row.slice());
  const pieces = state.pieces.map((p) => ({ ...p }));
  const setW = (x, y, d, v) => {
    if (d === "R") wr[y][x] = v; else if (d === "L") wr[y][x - 1] = v;
    else if (d === "D") wd[y][x] = v; else wd[y - 1][x] = v;
  };
  if (ui.brk) setW(ui.brk.x, ui.brk.y, ui.brk.dir, false);
  const edge = (x, y, d) => (d === "U" && y === 0) || (d === "D" && y === N - 1) ||
    (d === "L" && x === 0) || (d === "R" && x === N - 1);
  const wall = (x, y, d) => {
    if (edge(x, y, d)) return true;
    if (d === "R") return wr[y][x]; if (d === "L") return wr[y][x - 1];
    if (d === "D") return wd[y][x]; return wd[y - 1][x];
  };
  const at = (x, y) => pieces.find((p) => p.x === x && p.y === y);
  const buildable = (x, y) => Object.keys(DIRS).filter((d) => !wall(x, y, d));
  const step = (x, y, d) => {
    if (wall(x, y, d)) return null;
    const nx = x + DIRS[d][0], ny = y + DIRS[d][1];
    return at(nx, ny) ? null : [nx, ny];
  };
  const reach = (p) => {
    const out = new Map();
    if (p.kind === "house") {
      out.set(`${p.x},${p.y}`, [p.x, p.y]);
      let frontier = [[p.x, p.y]];
      for (let s = 0; s < 2; s++) {
        const next = [];
        for (const [x, y] of frontier) for (const d in DIRS) {
          const t = step(x, y, d);
          if (t && !out.has(`${t}`)) { out.set(`${t}`, t); next.push(t); }
        }
        frontier = next;
      }
    } else {
      for (const d in DIRS) {
        const a = step(p.x, p.y, d);
        if (!a) continue;
        out.set(`${a}`, a);
        for (const d2 of p.kind === "square" ? [d] : PERP[d]) {
          const b = step(a[0], a[1], d2);
          if (b && !(b[0] === p.x && b[1] === p.y)) out.set(`${b}`, b);
        }
      }
    }
    return [...out.values()].filter(([x, y]) => buildable(x, y).length);
  };

  const playing = state.phase === "play" && myTurn;
  const placing = state.phase === "place" && myTurn;
  let sel = ui.sel ? at(ui.sel[0], ui.sel[1]) : null;
  if (ui.dest && sel) { sel.x = ui.dest[0]; sel.y = ui.dest[1]; }
  const goCells = new Set(playing && ui.step === "move" && sel ? reach(sel).map((c) => `${c}`) : []);
  const mineOn = (x, y) => pieces.some((p) => p.seat === me && p.x === x && p.y === y);

  const send = (move) => setTriggerValue("move", { move, version });

  // --- 그리기 ---
  const tiles = labels.map((label, s) => {
    const cls = state.out.includes(s) ? "out" : (state.phase !== "end" && data.current_seat === s ? "on" : "");
    const kind = state.players === 2 ? "house" : "circle";
    return `<span class="tile ${cls}">${icon(s, kind)}${names[s]} <b>${state.score[s]}</b></span>`;
  }).join("");

  const last = state.last;
  let h = "";
  for (let gy = 0; gy < 2 * N - 1; gy++) for (let gx = 0; gx < 2 * N - 1; gx++) {
    const x = gx >> 1, y = gy >> 1;
    if (gy % 2 === 0 && gx % 2 === 0) {
      const p = at(x, y), own = state.owner[`${x},${y}`];
      const go = goCells.has(`${x},${y}`) && !(sel && p === sel);
      const can = p && playing && p.seat === me && ui.step !== "build" && !ui.brkMode && reach(p).length;
      const isLast = last && last.to && last.to[0] === x && last.to[1] === y;
      const cls = ["c", go ? "go" : own !== undefined ? `o${own}` : "", placing && !p ? "pl" : "",
        isLast ? "last" : ""].join(" ");
      const piece = p ? icon(p.seat, p.kind, `pc${p === sel ? " sel" : ""}${can ? " can" : ""}`) : "";
      h += `<div class="${cls}" data-x="${x}" data-y="${y}">${piece}</div>`;
    } else if (gy % 2 === 0) {
      const on = wr[y][x];
      const mine = ui.step === "build" && sel && !on &&
        sel.y === y && (sel.x === x || sel.x === x + 1);
      const brk = on && ui.brkMode && (mineOn(x, y) || mineOn(x + 1, y));
      const lw = last && last.wall && last.to && ((last.wall === "R" && last.to[0] === x && last.to[1] === y) ||
        (last.wall === "L" && last.to[0] === x + 1 && last.to[1] === y));
      h += `<div class="w${on && !brk ? (lw ? " lastw" : " on") : ""}${mine ? " mine" : ""}${brk ? " brk v" : ""}" data-w="R" data-x="${x}" data-y="${y}"></div>`;
    } else if (gx % 2 === 0) {
      const on = wd[y][x];
      const mine = ui.step === "build" && sel && !on &&
        sel.x === x && (sel.y === y || sel.y === y + 1);
      const brk = on && ui.brkMode && (mineOn(x, y) || mineOn(x, y + 1));
      const lw = last && last.wall && last.to && ((last.wall === "D" && last.to[0] === x && last.to[1] === y) ||
        (last.wall === "U" && last.to[0] === x && last.to[1] === y + 1));
      h += `<div class="w${on && !brk ? (lw ? " lastw" : " on") : ""}${mine ? " mine" : ""}${brk ? " brk" : ""}" data-w="D" data-x="${x}" data-y="${y}"></div>`;
    } else h += "<i></i>";
  }

  let hint = "";
  if (state.phase === "end") hint = "게임이 끝났습니다.";
  else if (state.out.includes(me)) hint = "게임에서 빠졌습니다.";
  else if (!myTurn) hint = state.phase === "place" ? "다른 플레이어가 말을 놓는 중입니다." : "다른 플레이어가 두는 중입니다.";
  else if (placing) {
    const mineCount = pieces.filter((p) => p.seat === me).length;
    const shape = state.players === 2 ? "" : mineCount ? "네모 " : "동그라미 ";
    hint = `빈 칸을 눌러 ${shape}말을 놓으세요.`;
  } else if (ui.brkMode) hint = "점선으로 바뀐 벽(내 말이 선 칸에 붙은 벽)을 눌러 부수세요.";
  else if (ui.step === "pick") hint = "움직일 내 말을 누르세요." + (ui.brk ? " (벽 하나를 부쉈어요)" : "");
  else if (ui.step === "move") {
    const rule = sel.kind === "house" ? "0~2칸, 말을 다시 누르면 제자리" :
      sel.kind === "circle" ? "동그라미: 한 칸 또는 ㄱ자" : "네모: 한 칸 또는 같은 방향 두 칸";
    hint = `동그라미 표시 칸으로 옮기세요. (${rule})`;
  } else hint = "말 옆 빗금 막대 중 하나를 눌러 벽을 세우세요. 누르면 바로 둡니다.";

  const breakOn = state.wall_break !== false;
  const canBreak = breakOn && playing && !state.broken[me] && !ui.brk && ui.step === "pick";
  const dirty = ui.step !== "pick" || ui.brk || ui.brkMode;
  let bar = `<div class="hint">${hint}</div>`;
  if (playing) {
    if (breakOn)
      bar += `<button data-act="brk" class="${ui.brkMode ? "on" : ""}" ${canBreak || ui.brkMode ? "" : "disabled"}>` +
        `${ui.brkMode ? "부수기 취소" : state.broken[me] ? "벽 부수기 사용함" : "벽 부수기 (1회)"}</button>`;
    bar += `<button data-act="reset" ${dirty ? "" : "disabled"}>처음부터</button>`;
  }

  let rank = "";
  if (state.ranking) {
    rank = `<div class="rank">${state.ranking.map((r) =>
      `<div class="${r.seat === me ? "me" : ""}"><span>${r.place}위 · ${labels[r.seat]} ${names[r.seat]}` +
      `${r.out ? " (빠짐)" : ""}</span><span>${r.out ? "-" : r.score + "칸"}</span></div>`).join("")}</div>`;
  }

  const timer = root.__end != null && state.phase !== "end"
    ? `<div class="timer"><i></i><span>${myTurn ? "내 차례 남은 시간" : "이번 차례 남은 시간"}</span><b></b></div>` : "";
  const firstName = names[state.first_seat] !== undefined ? `${labels[state.first_seat]} ${names[state.first_seat]}` : "";
  const opts = `<div class="opts">시간 제한 ${state.time_limit ? state.time_limit + "초" : "없음"} · ` +
    `벽 부수기 ${breakOn ? "사용" : "사용 안 함"}${firstName ? ` · 선 ${firstName}` : ""}</div>`;
  const g = N > 7 ? 5 : 7;
  root.innerHTML = timer + `<div class="top">${tiles}</div>` +
    `<div class="frame"><div class="board" style="grid-template-columns:repeat(${N - 1},minmax(0,1fr) ${g}px) minmax(0,1fr);` +
    `grid-template-rows:repeat(${N - 1},auto ${g}px) auto;--hv:var(--h${me});` +
    `--hv-last:${last && last.seat !== undefined ? `var(--h${last.seat})` : "var(--ink)"}">${h}</div></div>` +
    `<div class="bar">${bar}</div>${rank}${opts}`;
  tick(root);

  // --- 조작 ---
  const rerender = () => draw(root);
  root.onclick = (event) => {
    const target = event.target.closest("[data-x],[data-act]");
    if (!target) return;
    const act = target.dataset.act;
    if (act === "brk") { ui.brkMode = !ui.brkMode; ui.sel = null; ui.dest = null; ui.step = "pick"; return rerender(); }
    if (act === "reset") { root.__ui = fresh(version); return rerender(); }
    const x = +target.dataset.x, y = +target.dataset.y;

    if (target.dataset.w) {
      const d = target.dataset.w;
      if (ui.brkMode && target.classList.contains("brk")) {
        // 내 말이 선 칸을 기준으로 부술 벽을 적는다
        const [bx, by, bd] = d === "R" ? (mineOn(x, y) ? [x, y, "R"] : [x + 1, y, "L"])
          : (mineOn(x, y) ? [x, y, "D"] : [x, y + 1, "U"]);
        ui.brk = { x: bx, y: by, dir: bd }; ui.brkMode = false;
        return rerender();
      }
      if (ui.step === "build" && target.classList.contains("mine") && sel) {
        const side = d === "R" ? (sel.x === x ? "R" : "L") : (sel.y === y ? "D" : "U");
        const move = { type: "move", from: ui.sel, to: [sel.x, sel.y], wall: side };
        if (ui.brk) move.break = ui.brk;
        return send(move);
      }
      return;
    }

    if (placing) { if (!at(x, y)) send({ type: "place", x, y }); return; }
    if (!playing || ui.brkMode) return;
    const p = at(x, y);
    if (ui.step === "move" && sel && p === sel && sel.kind === "house") {
      ui.dest = [sel.x, sel.y]; ui.step = "build"; return rerender();
    }
    if ((ui.step === "pick" || ui.step === "move") && p && p.seat === me && p !== sel && reach(p).length) {
      ui.sel = [p.x, p.y]; ui.dest = null; ui.step = "move"; return rerender();
    }
    if (ui.step === "move" && goCells.has(`${x},${y}`)) {
      ui.dest = [x, y]; ui.step = "build"; return rerender();
    }
  };
}
"""

_board = st.components.v2.component("wallgo_board", html='<div class="wg"></div>', css=_CSS, js=_JS)


def render(snapshot: RoomSnapshot, my_seat: int, on_move: Callable[[Move, int], None]) -> None:
    """판을 그린다. 한 차례를 다 고르면 `on_move(한 수, 고를 때 보고 있던 version)`을 호출한다."""
    rules = get_rules(snapshot.game_key)
    names = ["" for _ in rules.seat_labels]
    for player in snapshot.players:
        names[player.seat] = _html_escape(player.display_name)
    state = snapshot.state
    my_turn = (
        snapshot.status == RoomStatus.PLAYING
        and snapshot.current_seat == my_seat
        and my_seat not in state.get("out", [])
    )
    deadline = state.get("turn_deadline")
    playing = snapshot.status == RoomStatus.PLAYING
    seconds_left = max(0.0, deadline - time.time()) if deadline and playing else None
    key = f"wallgo_board_{snapshot.room_id}"

    def handle_click() -> None:
        clicked = st.session_state[key].move
        if clicked:
            on_move(clicked["move"], clicked["version"])

    _board(
        key=key,
        data={
            "state": state,
            "version": snapshot.version,
            "my_seat": my_seat,
            "my_turn": my_turn,
            "current_seat": snapshot.current_seat,
            "labels": list(rules.seat_labels),
            "names": names,
            "seconds_left": seconds_left,
        },
        width=_BOARD_WIDTH,
        on_move_change=handle_click,
    )


def _html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )
