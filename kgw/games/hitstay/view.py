"""HIT/STAY 테이블 화면.

V1_HIT/STAY 테이블 최초 작성: 라운드 정보·덱, 플레이어별 칩과 카드, 공개 카드 고르기,
체크/콜/레이즈/폴드, HIT/STAY, 행동 기록, 지난 라운드 결과, 남은 시간, 최종 순위

게임 상태 전체가 아니라 `visible_state`로 거른 값만 브라우저에 보낸다. 남의 숨긴 카드와
덱 순서는 화면에 그리지 않더라도 전송되면 개발자 도구로 볼 수 있기 때문이다.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import streamlit as st

from kgw.db.models import RoomStatus
from kgw.games.base import GameRules, Move, State, game_options, simultaneous_seats
from kgw.games.hitstay.rules import legal_actions, visible_state
from kgw.games.registry import get_rules
from kgw.services.room_service import RoomSnapshot

_TABLE_WIDTH = 720  # px
# static/ 폴더 기준. 페이지 주소에 대한 상대 경로여야 Streamlit Cloud에서도 맞는다.
_OTHER_CARD_BACK = "app/static/hitstay/cardback1.png"  # 남의 숨긴 카드
_DECK_CARD_BACK = "app/static/hitstay/cardback2.png"  # 덱 더미

_CSS = """
.hs { --felt:#1f5d45; --felt2:#174a37; --paper:#fbf7ef; --ink:#23281f; --mute:#6c7266;
  --gold:#e2b84a; --red:#c8453b; --blue:#2f5f9e;
  font-family:"Noto Sans KR", system-ui, sans-serif; color:var(--ink); }
.timer { position:relative; height:28px; border:2px solid var(--ink); margin-bottom:8px;
  display:flex; align-items:center; justify-content:space-between; padding:0 10px; font-size:14px;
  overflow:hidden; isolation:isolate; background:var(--paper); }
.timer i { position:absolute; inset:0 auto 0 0; background:#cfe3d6; z-index:-1; }
.timer.low { background:var(--ink); color:var(--paper); }
.timer.low i { display:none; }
.table { background:radial-gradient(circle at 50% 30%, var(--felt), var(--felt2)); border-radius:14px;
  padding:12px; color:var(--paper); }
.center { display:flex; align-items:center; gap:14px; flex-wrap:wrap; padding:6px 4px 12px;
  border-bottom:1px solid rgba(255,255,255,.18); margin-bottom:8px; }
.stat { display:flex; flex-direction:column; align-items:center; min-width:56px; }
.stat small { font-size:12px; opacity:.8; }
.stat b { font-size:22px; }
.stat.limit b { color:var(--gold); font-size:28px; }
.deck { display:flex; align-items:center; gap:6px; margin-left:auto; }
.deck img { width:40px; height:56px; border-radius:4px; box-shadow:2px 2px 0 rgba(0,0,0,.35); }
.seat { display:grid; grid-template-columns:150px 1fr; gap:10px; align-items:center;
  padding:8px; border-radius:10px; margin:4px 0; }
.seat.on { background:rgba(226,184,74,.22); outline:2px solid var(--gold); }
.seat.fold, .seat.out { opacity:.45; }
.who { font-size:14px; line-height:1.45; }
.who .nm { font-weight:700; font-size:15px; }
.badge { display:inline-block; font-size:11px; padding:0 6px; border-radius:8px; margin-left:4px;
  background:var(--gold); color:var(--ink); font-weight:700; }
.badge.st { background:var(--paper); }
.cards { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
.card { width:46px; height:64px; border-radius:6px; background:var(--paper); color:var(--ink);
  display:grid; place-items:center; font-size:24px; font-weight:800; position:relative;
  box-shadow:2px 2px 0 rgba(0,0,0,.35); border:2px solid #d8cfbd; }
.card.neg { color:var(--blue); }
.card.top { color:var(--red); }
.card.m3 { background:#2b1e4a; color:var(--gold); border:3px solid var(--gold); }
.card.hid { border:2px dashed var(--mute); background:#eee6d6; }
.card.hid::after { content:"나만"; position:absolute; bottom:1px; font-size:10px; font-weight:600;
  color:var(--mute); }
.card.m3.hid { background:#2b1e4a; border:3px dashed var(--gold); }
.card.m3.hid::after { color:var(--gold); }
.card.pick { cursor:pointer; outline:3px solid var(--gold); }
.card.pick:hover { transform:translateY(-3px); }
img.back { width:46px; height:64px; border-radius:6px; box-shadow:2px 2px 0 rgba(0,0,0,.35); }
.sum { margin-left:8px; font-size:14px; background:rgba(0,0,0,.25); padding:2px 8px; border-radius:8px; }
.bar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:10px; }
.hint { font-size:14px; color:var(--mute); flex:1 1 220px; }
.hs button { font:inherit; color:var(--ink); background:var(--paper); border:2px solid var(--ink);
  padding:6px 12px; cursor:pointer; min-height:38px; border-radius:6px; }
.hs button.main { background:var(--ink); color:var(--paper); }
.hs button:disabled { opacity:.35; cursor:not-allowed; }
.amt { display:inline-flex; align-items:center; gap:4px; }
.amt b { min-width:28px; text-align:center; font-size:18px; }
.panel { margin-top:10px; border:2px solid var(--ink); background:var(--paper); }
.panel h4 { margin:0; padding:6px 10px; font-size:14px; background:var(--ink); color:var(--paper); }
.panel div.row { display:flex; justify-content:space-between; gap:8px; padding:6px 10px;
  border-top:1px solid #e3dccd; font-size:14px; align-items:center; }
.panel div.row:first-of-type { border-top:0; }
.panel .mini { display:inline-flex; gap:3px; }
.panel .mini span { min-width:22px; text-align:center; border:1px solid #cfc6b4; border-radius:3px;
  font-weight:700; }
.panel .mini span.m3 { background:#2b1e4a; color:var(--gold); }
.win { font-weight:700; }
.log { max-height:150px; overflow:auto; }
.opts { font-size:13px; color:var(--mute); margin-top:8px; }
"""

_JS = """
const fresh = (version) => ({ version, amount: 1 });

export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector(".hs");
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

function face(value, cls = "", index = null) {
  const kind = value === -3 ? "m3" : value < 0 ? "neg" : value >= 6 ? "top" : "";
  const attr = index === null ? "" : ` data-card="${index}"`;
  return `<div class="card ${kind} ${cls}"${attr}>${value}</div>`;
}

function mini(cards) {
  return `<span class="mini">${cards.map((v) => `<span class="${v === -3 ? "m3" : ""}">${v}</span>`).join("")}</span>`;
}

function draw(root) {
  const { data, setTriggerValue } = root.__args;
  const { state, version, my_seat: me, my_turn: myTurn, actions, labels, names, backs } = data;
  const ui = root.__ui;
  const send = (move) => setTriggerValue("move", { move, version });
  const who = (s) => `${labels[s]} ${names[s]}`;
  const ended = state.phase === "end";

  const timer = root.__end != null && !ended
    ? `<div class="timer"><i></i><span>${myTurn ? "내 차례 남은 시간" : "이번 차례 남은 시간"}</span><b></b></div>` : "";

  const center = `<div class="center">` +
    `<div class="stat"><small>라운드</small><b>${state.round}</b></div>` +
    `<div class="stat limit"><small>🎲 한계 숫자</small><b>${state.limit}</b></div>` +
    `<div class="stat"><small>팟</small><b>${state.pot}</b></div>` +
    `<div class="stat"><small>기본 베팅</small><b>${state.base_bet}</b></div>` +
    `<div class="stat"><small>베팅 상한</small><b>${state.cap}</b></div>` +
    `<div class="deck"><img src="${backs.deck}" alt="덱"><span>덱 ${state.deck_count}장</span></div></div>`;

  const phaseName = { reveal: "공개 카드 고르기", bet1: "1차 베팅", hit: "HIT / STAY", bet2: "2차 베팅", end: "게임 끝" };
  const seats = state.hands.map((hand, s) => {
    const out = state.out.includes(s), folded = state.folded.includes(s);
    const on = !ended && (state.phase === "reveal" ? !hand.chosen && !out : data.current_seat === s);
    let status = "";
    if (out) status = "탈락";
    else if (folded) status = "폴드";
    else if (state.phase === "reveal") status = hand.chosen ? "골랐음" : "고르는 중";
    else if (state.phase === "hit" && state.stayed.includes(s)) status = "STAY";
    const lead = s === state.lead_seat && !ended ? `<span class="badge">선</span>` : "";
    const badge = status ? `<span class="badge st">${status}</span>` : "";
    const mine = s === me && !out;
    const picking = mine && myTurn && actions.reveal;
    const cards = hand.cards.map((value, i) => {
      if (value === null) return `<img class="back" src="${backs.other}" alt="숨긴 카드">`;
      const hidden = mine && !hand.open.includes(i);
      return face(value, `${hidden ? "hid" : ""} ${picking ? "pick" : ""}`, picking ? i : null);
    }).join("");
    const total = mine && hand.cards.length ? `<span class="sum">내 합 ${hand.cards.reduce((a, b) => a + b, 0)}</span>` : "";
    return `<div class="seat ${on ? "on" : ""} ${folded ? "fold" : ""} ${out ? "out" : ""}">` +
      `<div class="who"><div class="nm">${who(s)}${s === me ? " (나)" : ""}${lead}${badge}</div>` +
      `<div>칩 ${state.chips[s]} · 낸 칩 ${state.paid[s] || 0}</div></div>` +
      `<div class="cards">${cards}${total}</div></div>`;
  }).join("");

  let hint = "", buttons = "";
  if (ended) hint = "게임이 끝났습니다.";
  else if (state.out.includes(me)) hint = "게임에서 빠졌습니다.";
  else if (!myTurn) hint = `${phaseName[state.phase]} · ${state.phase === "reveal" ? "다른 플레이어가 고르는 중입니다." : "다른 플레이어의 차례입니다."}`;
  else if (actions.reveal) hint = "공개할 카드 1장을 누르세요. 누르면 바로 정해지고 바꿀 수 없습니다.";
  else if (state.phase === "hit") {
    hint = "카드를 더 받을까요? STAY하면 이번 라운드에는 더 받을 수 없습니다.";
    buttons = `<button data-act="hit" class="main">HIT</button><button data-act="stay">STAY</button>`;
  } else {
    hint = phaseName[state.phase];
    const max = actions.raise_max;
    ui.amount = Math.max(1, Math.min(ui.amount, max || 1));
    buttons = (actions.check ? `<button data-act="check">체크</button>` : `<button data-act="call">콜 ${actions.call}</button>`) +
      `<span class="amt"><button data-act="dec" ${max && ui.amount > 1 ? "" : "disabled"}>−</button><b>${max ? ui.amount : 0}</b>` +
      `<button data-act="inc" ${max && ui.amount < max ? "" : "disabled"}>+</button>` +
      `<button data-act="max" ${max ? "" : "disabled"}>최대</button></span>` +
      `<button data-act="raise" class="main" ${max ? "" : "disabled"}>레이즈</button>` +
      `<button data-act="fold">폴드</button>`;
  }

  const log = state.log.length ? `<div class="panel"><h4>이번 라운드 기록</h4><div class="log">` +
    state.log.map((e) => `<div class="row"><span>${e.seat === null ? "📢" : who(e.seat)}</span><span>${e.text}</span></div>`).join("") +
    `</div></div>` : "";

  let last = "";
  const lr = state.last_round;
  if (lr) {
    const shown = Object.keys(lr.shown);
    const rows = shown.length
      ? shown.map((s) => {
          const h = lr.shown[s], gain = lr.gains[s];
          const over = h.total > lr.limit ? " (버스트)" : "";
          return `<div class="row ${gain ? "win" : ""}"><span>${who(+s)} ${mini(h.cards)}</span>` +
            `<span>합 ${h.total}${over}${gain ? ` · +${gain}칩` : ""}</span></div>`;
        }).join("")
      : Object.entries(lr.gains).map(([s, g]) => `<div class="row win"><span>${who(+s)}</span><span>나머지가 모두 폴드 · +${g}칩</span></div>`).join("");
    const outs = lr.out.length ? `<div class="row"><span>탈락</span><span>${lr.out.map(who).join(", ")}</span></div>` : "";
    last = `<div class="panel"><h4>지난 라운드 (${lr.round}라운드 · 한계 ${lr.limit} · 팟 ${lr.pot})</h4>${rows}${outs}</div>`;
  }

  const rank = state.ranking ? `<div class="panel"><h4>최종 순위</h4>` + state.ranking.map((r) =>
    `<div class="row ${r.seat === me ? "win" : ""}"><span>${r.place}위 · ${who(r.seat)}</span><span>${r.out ? "탈락" : r.chips + "칩"}</span></div>`).join("") + `</div>` : "";

  root.innerHTML = timer + `<div class="table">${center}${seats}</div>` +
    `<div class="bar"><div class="hint">${hint}</div>${buttons}</div>` + rank + last + log +
    `<div class="opts">${data.options_text}</div>`;
  tick(root);

  root.onclick = (event) => {
    const target = event.target.closest("[data-act],[data-card]");
    if (!target || !myTurn) return;
    if (target.dataset.card !== undefined) {
      if (actions.reveal) send({ type: "reveal", card: +target.dataset.card });
      return;
    }
    const act = target.dataset.act, max = actions.raise_max;
    if (act === "dec") { ui.amount = Math.max(1, ui.amount - 1); return draw(root); }
    if (act === "inc") { ui.amount = Math.min(max, ui.amount + 1); return draw(root); }
    if (act === "max") { ui.amount = max; return draw(root); }
    if (act === "raise") return send({ type: "raise", amount: ui.amount });
    send({ type: act });
  };
}
"""

_table = st.components.v2.component(
    "hitstay_table", html='<div class="hs"></div>', css=_CSS, js=_JS
)


def render(snapshot: RoomSnapshot, my_seat: int, on_move: Callable[[Move, int], None]) -> None:
    """테이블을 그린다. 행동을 고르면 `on_move(행동, 고를 때 보고 있던 version)`을 호출한다."""
    rules = get_rules(snapshot.game_key)
    names = ["" for _ in rules.seat_labels]
    for player in snapshot.players:
        names[player.seat] = _html_escape(player.display_name)
    state = snapshot.state
    playing = snapshot.status == RoomStatus.PLAYING
    waiting = simultaneous_seats(rules, state)
    my_turn = (
        playing
        and my_seat not in state.get("out", [])
        and (my_seat in waiting if waiting else snapshot.current_seat == my_seat)
    )
    deadline = state.get("turn_deadline")
    seconds_left = max(0.0, deadline - time.time()) if deadline and playing else None
    key = f"hitstay_table_{snapshot.room_id}"

    def handle_click() -> None:
        clicked = st.session_state[key].move
        if clicked:
            on_move(clicked["move"], clicked["version"])

    _table(
        key=key,
        data={
            "state": visible_state(state, my_seat),
            "version": snapshot.version,
            "my_seat": my_seat,
            "my_turn": my_turn,
            "actions": legal_actions(state, my_seat) if my_turn else {},
            "current_seat": snapshot.current_seat,
            "labels": list(rules.seat_labels),
            "names": names,
            "seconds_left": seconds_left,
            "backs": {"other": _OTHER_CARD_BACK, "deck": _DECK_CARD_BACK},
            "options_text": _options_text(rules, state),
        },
        width=_TABLE_WIDTH,
        on_move_change=handle_click,
    )


def _options_text(rules: GameRules, state: State) -> str:
    """'차례별 시간 제한 60초 · 덱 구성 -3 카드 사용 (-1 1장 → -3)'처럼 방 옵션을 보여 준다."""
    options = state.get("options") or {}
    parts = []
    for spec in game_options(rules):
        label = dict(spec.choices).get(options.get(spec.key, spec.default))
        if label is not None:
            parts.append(f"{spec.label} {label}")
    return " · ".join(parts)


def _html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )
