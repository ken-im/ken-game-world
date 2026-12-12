"""HIT/STAY 규칙 (2~6인). 세부 규칙은 docs/PRD-game-20261212.md의 HS-01~17.

V1_HIT/STAY 규칙 최초 작성: 라운드(기본 베팅·주사위·배분) → 공개 카드 동시 선택 → 1차 베팅 →
HIT/STAY → 2차 베팅 → 쇼다운. 칩이 0이 되면 탈락하고 최후의 1인이 이긴다.

- 한 사람이 한 라운드에 팟에 내는 총액(기본 베팅 포함)은 라운드 시작 때 생존자의 최소 칩
  (`cap`)을 넘지 않는다. 모두 그만큼 낼 수 있으므로 사이드 팟이 없다.
- 공개 카드 고르기(`reveal`)는 모두 동시에 한다. 이때는 차례 좌석이 없고(`next_seat=None`)
  `simultaneous_seats`가 아직 고르지 않은 좌석을 알려 준다.
- 남의 숨긴 카드와 덱은 `visible_state`로 걸러서 화면에 보낸다.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from kgw import config
from kgw.games.base import Move, MoveResult, OptionSpec, State

SEAT_LABELS = ("🔴", "🔵", "🟢", "🟡", "🟣", "🟠")
MIN_PLAYERS, MAX_PLAYERS = 2, 6

REASON_LAST = "LAST_SURVIVOR"

BET_PHASES = ("bet1", "bet2")
BET_ACTIONS = ("check", "call", "raise", "fold")

OPTIONS = (
    OptionSpec(
        "time_limit",
        "차례별 시간 제한",
        ((0, "없음"), (30, "30초"), (60, "60초"), (90, "90초")),
        60,
    ),
    OptionSpec(
        "deck",
        "덱 구성",
        (("standard", "기본 (-1 7장)"), ("minus3", "-3 카드 사용 (-1 1장 → -3)")),
        "standard",
    ),
)
_PLAIN_OPTIONS = {"time_limit": 0, "deck": "standard"}


class HitStayRules:
    display_name: str
    game_key: str
    min_players: int
    max_players: int
    seat_labels: tuple[str, ...]
    options = OPTIONS

    def __init__(self, players: int, rng: random.Random | None = None) -> None:
        if not MIN_PLAYERS <= players <= MAX_PLAYERS:
            raise ValueError(f"HIT/STAY는 {MIN_PLAYERS}~{MAX_PLAYERS}인만 지원합니다: {players}")
        self.players = players
        self.game_key = f"hitstay{players}"
        self.display_name = f"HIT/STAY ({players}인)"
        self.min_players = self.max_players = players
        self.seat_labels = SEAT_LABELS[:players]
        self.rng = rng or random.Random()

    # --- 게임 인터페이스 ---------------------------------------------------------------

    def initial_state(self) -> State:
        """옵션 없이 시작: 시간 제한 없음, 기본 덱."""
        return self.initial_state_with(_PLAIN_OPTIONS)

    def initial_state_with(self, options: dict[str, Any]) -> State:
        n = self.players
        first = self.rng.randrange(n)
        state: State = {
            "options": dict(options),
            "time_limit": int(options.get("time_limit", 0)),
            "turn_deadline": None,  # 서버가 차례마다 채운다 (epoch 초)
            "players": n,
            "first_seat": first,
            "round": 0,
            "chips": [config.HITSTAY_START_CHIPS] * n,
            "out": [],  # 빠진 좌석, 빠진 순서대로
            "out_info": [],  # 빠진 좌석의 라운드와 그 라운드 시작 칩 (순위 계산용)
            "last_round": None,
            "ranking": None,
        }
        _start_round(state, first, self.rng)
        return state

    def simultaneous_seats(self, state: State) -> list[int]:
        """공개 카드를 아직 고르지 않은 좌석. 고르는 단계가 아니면 빈 목록."""
        if state["phase"] != "reveal":
            return []
        return [s for s in active_seats(state) if not state["hands"][s]["chosen"]]

    def validate_move(self, state: State, seat: int, move: Move) -> str | None:
        phase, kind = state["phase"], move.get("type")
        if phase == "end":
            return "게임이 끝났습니다."
        if seat in state["out"]:
            return "이미 빠진 플레이어입니다."
        if phase == "reveal":
            if kind != "reveal":
                return "공개할 카드를 먼저 골라 주세요."
            if state["hands"][seat]["chosen"]:
                return "이미 공개할 카드를 골랐습니다."
            card = move.get("card")
            if type(card) is not int or not 0 <= card < config.HITSTAY_HAND_SIZE:
                return "공개할 카드를 골라 주세요."
            return None
        if seat in state["folded"]:
            return "이번 라운드를 포기했습니다."
        if phase in BET_PHASES:
            if kind not in BET_ACTIONS:
                return "체크, 콜, 레이즈, 폴드 중에서 골라 주세요."
            return _validate_bet(state, seat, move)
        if kind not in ("hit", "stay"):
            return "HIT 또는 STAY를 골라 주세요."
        if seat in state["stayed"]:
            return "이미 STAY했습니다."
        return None

    def apply_move(self, state: State, seat: int, move: Move) -> MoveResult:
        new = copy.deepcopy(state)
        if new["phase"] == "reveal":
            return self._apply_reveal(new, seat, move["card"])
        if new["phase"] in BET_PHASES:
            return self._apply_bet(new, seat, move)
        return self._apply_hit_stay(new, seat, move["type"])

    def eliminate(self, state: State, seat: int, current_seat: int | None) -> MoveResult:
        """기권하거나 접속이 끊긴 플레이어를 뺀다. 이번 라운드는 폴드로 보고, 남은 칩은 없앤다."""
        new = copy.deepcopy(state)
        if seat in new["out"] or new["phase"] == "end":
            return MoveResult(state=new, next_seat=current_seat)
        new["out_info"].append(
            {"seat": seat, "round": new["round"], "start_chips": new["round_chips"][seat]}
        )
        new["out"].append(seat)
        new["chips"][seat] = 0
        if seat not in new["folded"]:
            new["folded"].append(seat)
        _log(new, seat, "게임에서 빠짐")

        alive = active_seats(new)
        if len(alive) == 1:
            new["chips"][alive[0]] += new["pot"]
            new["pot"] = 0
            return _finish(new)
        if new["phase"] == "reveal":
            if self.simultaneous_seats(new):
                return MoveResult(state=new, next_seat=None)
            return self._begin_betting(new, "bet1")
        live = live_seats(new)
        if len(live) == 1:
            return self._settle(new, {live[0]: new["pot"]}, shown={})
        if new["phase"] in BET_PHASES:
            if _betting_done(new):
                return self._after_betting(new)
            if current_seat == seat or current_seat is None:
                return MoveResult(state=new, next_seat=_next_bettor(new, seat))
            return MoveResult(state=new, next_seat=current_seat)
        waiting = _hit_waiting(new)
        if not waiting:
            return self._begin_betting(new, "bet2")
        if current_seat == seat or current_seat is None:
            return MoveResult(state=new, next_seat=_next_in(new, seat, waiting))
        return MoveResult(state=new, next_seat=current_seat)

    def auto_move(self, state: State, seat: int, rng: random.Random | None = None) -> Move:
        """시간 초과 때 대신 둘 수 (HS-14)."""
        phase = state["phase"]
        if phase == "reveal":
            return {"type": "reveal", "card": 0, "auto": True}
        if phase in BET_PHASES:
            kind = "check" if state["bet"][seat] == state["stake"] else "fold"
            return {"type": kind, "auto": True}
        return {"type": "stay", "auto": True}

    def out_seats(self, state: State) -> list[int]:
        return list(state.get("out", []))

    def progress_text(self, state: State) -> str:
        return f"{state.get('round', 0)}라운드"

    def describe_reason(self, reason: str) -> str:
        return {REASON_LAST: "최후의 1인"}.get(reason, reason)

    # --- 단계별 처리 --------------------------------------------------------------------

    def _apply_reveal(self, state: State, seat: int, card: int) -> MoveResult:
        hand = state["hands"][seat]
        hand["open"] = [card]
        hand["chosen"] = True
        if self.simultaneous_seats(state):
            return MoveResult(state=state, next_seat=None)
        _log(state, None, "모두 공개할 카드를 골랐습니다.")
        return self._begin_betting(state, "bet1")

    def _apply_bet(self, state: State, seat: int, move: Move) -> MoveResult:
        kind = move["type"]
        if kind == "check":
            state["acted"].append(seat)
            _log(state, seat, "체크")
        elif kind == "call":
            amount = state["stake"] - state["bet"][seat]
            _pay(state, seat, amount)
            state["acted"].append(seat)
            _log(state, seat, f"콜 {amount}")
        elif kind == "raise":
            state["stake"] += move["amount"]
            _pay(state, seat, state["stake"] - state["bet"][seat])
            state["acted"] = [seat]
            _log(state, seat, f"레이즈 +{move['amount']}")
        else:
            state["folded"].append(seat)
            _log(state, seat, "폴드")

        live = live_seats(state)
        if len(live) == 1:
            return self._settle(state, {live[0]: state["pot"]}, shown={})
        if _betting_done(state):
            return self._after_betting(state)
        return MoveResult(state=state, next_seat=_next_bettor(state, seat))

    def _apply_hit_stay(self, state: State, seat: int, kind: str) -> MoveResult:
        hand = state["hands"][seat]
        if kind == "hit":
            card = state["deck"].pop()
            hand["cards"].append(card)
            hand["open"].append(len(hand["cards"]) - 1)
            _log(state, seat, f"HIT → {card}")
        else:
            state["stayed"].append(seat)
            _log(state, seat, "STAY")
        if not state["deck"]:
            _log(state, None, "덱이 다 떨어졌습니다.")
            return self._begin_betting(state, "bet2")
        waiting = _hit_waiting(state)
        if not waiting:
            return self._begin_betting(state, "bet2")
        return MoveResult(state=state, next_seat=_next_in(state, seat, waiting))

    def _begin_betting(self, state: State, phase: str) -> MoveResult:
        state["phase"] = phase
        state["bet"] = [0] * state["players"]
        state["stake"] = 0
        state["acted"] = []
        live = live_seats(state)
        return MoveResult(state=state, next_seat=_first_from_lead(state, live))

    def _after_betting(self, state: State) -> MoveResult:
        if state["phase"] == "bet2":
            return self._showdown(state)
        if not state["deck"]:
            return self._begin_betting(state, "bet2")
        state["phase"] = "hit"
        state["stayed"] = []
        return MoveResult(state=state, next_seat=_first_from_lead(state, _hit_waiting(state)))

    def _showdown(self, state: State) -> MoveResult:
        live = live_seats(state)
        limit = state["limit"]
        keys = {}
        shown = {}
        for seat in live:
            cards = state["hands"][seat]["cards"]
            keys[seat] = rank_key(sum(cards), len(cards), limit)
            shown[str(seat)] = {"cards": list(cards), "total": sum(cards)}
        best = min(keys.values())
        winners = [s for s in _clockwise_from(state, state["lead_seat"]) if keys.get(s) == best]
        return self._settle(state, split_pot(state["pot"], winners), shown)

    def _settle(self, state: State, gains: dict[int, int], shown: dict[str, Any]) -> MoveResult:
        """팟을 나눠 주고, 칩이 0인 사람을 탈락시키고, 다음 라운드를 시작하거나 끝낸다."""
        for seat, gain in gains.items():
            state["chips"][seat] += gain
        newly_out = [s for s in active_seats(state) if state["chips"][s] == 0]
        for seat in newly_out:
            state["out_info"].append(
                {"seat": seat, "round": state["round"], "start_chips": state["round_chips"][seat]}
            )
            state["out"].append(seat)
        state["last_round"] = {
            "round": state["round"],
            "limit": state["limit"],
            "pot": state["pot"],
            "gains": {str(s): g for s, g in gains.items()},
            "shown": shown,
            "out": newly_out,
        }
        state["pot"] = 0

        alive = active_seats(state)
        if len(alive) == 1:
            return _finish(state)
        lead = _next_in(state, state["lead_seat"], alive)
        _start_round(state, lead, self.rng)
        return MoveResult(state=state, next_seat=None)


# --- 공개 도우미 (화면과 테스트에서도 쓴다) ----------------------------------------------


def build_deck(kind: str) -> list[int]:
    counts = config.HITSTAY_DECKS.get(kind) or config.HITSTAY_DECKS["standard"]
    return [value for value, count in counts.items() for _ in range(count)]


def base_bet_for(round_no: int) -> int:
    return 1 + (round_no - 1) // config.HITSTAY_BASE_BET_STEP_ROUNDS


def rank_key(total: int, card_count: int, limit: int) -> tuple[int, int, int]:
    """작을수록 앞선다. 버스트하지 않은 사람이 항상 버스트한 사람보다 앞선다."""
    if total <= limit:
        return (0, limit - total, -card_count)
    return (1, total - limit, -card_count)


def split_pot(pot: int, winners: list[int]) -> dict[int, int]:
    """팟을 나눈다. `winners`는 선부터 시계 방향 순서이고, 나머지는 앞사람부터 1칩씩 준다."""
    share, rest = divmod(pot, len(winners))
    return {seat: share + (1 if i < rest else 0) for i, seat in enumerate(winners)}


def active_seats(state: State) -> list[int]:
    return [s for s in range(state["players"]) if s not in state["out"]]


def live_seats(state: State) -> list[int]:
    """이번 라운드에서 폴드하지 않은 생존자."""
    return [s for s in active_seats(state) if s not in state["folded"]]


def legal_actions(state: State, seat: int) -> dict[str, Any]:
    """지금 단계에서 `seat`이 할 수 있는 행동. 차례인지는 따로 확인한다."""
    actions: dict[str, Any] = {
        "reveal": False,
        "check": False,
        "call": 0,
        "raise_max": 0,
        "fold": False,
        "hit": False,
        "stay": False,
    }
    phase = state["phase"]
    if phase == "end" or seat in state["out"]:
        return actions
    if phase == "reveal":
        actions["reveal"] = not state["hands"][seat]["chosen"]
        return actions
    if seat in state["folded"]:
        return actions
    if phase in BET_PHASES:
        to_call = state["stake"] - state["bet"][seat]
        actions["check"] = to_call == 0
        actions["call"] = to_call
        actions["raise_max"] = max(0, state["cap"] - state["paid"][seat] - to_call)
        actions["fold"] = True
        return actions
    waiting = seat not in state["stayed"]
    actions["hit"] = actions["stay"] = waiting
    return actions


def visible_state(state: State, seat: int | None) -> State:
    """`seat`이 볼 수 있는 값만 담은 새 상태. 남의 숨긴 카드 값과 덱 순서는 넣지 않는다."""
    public_keys = (
        "options", "time_limit", "players", "first_seat", "round", "lead_seat", "phase",
        "chips", "out", "limit", "base_bet", "cap", "pot", "paid", "bet", "stake",
        "folded", "stayed", "log", "last_round", "ranking",
    )  # fmt: skip
    visible: State = {key: copy.deepcopy(state.get(key)) for key in public_keys}
    visible["deck_count"] = len(state.get("deck", []))
    me = seat if seat is not None and seat not in state["out"] else None
    hands = []
    for s, hand in enumerate(state["hands"]):
        cards, opened = hand["cards"], set(hand["open"])
        if s == me:
            hands.append({"cards": list(cards), "open": sorted(opened), "chosen": hand["chosen"]})
            continue
        if state["phase"] == "reveal":
            opened = set()  # 모두 고를 때까지 남이 고른 카드는 보이지 않는다
        hands.append(
            {
                "cards": [value if i in opened else None for i, value in enumerate(cards)],
                "open": sorted(opened),
                "chosen": hand["chosen"],
            }
        )
    visible["hands"] = hands
    return visible


# --- 내부 도우미 ---------------------------------------------------------------------


def _start_round(state: State, lead: int, rng: random.Random) -> None:
    """기본 베팅을 걷고, 한계 숫자를 정하고, 카드를 3장씩 나눈다."""
    n = state["players"]
    alive = active_seats(state)
    state["round"] += 1
    state["lead_seat"] = lead
    state["round_chips"] = list(state["chips"])
    cap = min(state["chips"][s] for s in alive)
    base = min(base_bet_for(state["round"]), cap)
    state["cap"] = cap
    state["base_bet"] = base
    state["paid"] = [0] * n
    state["pot"] = 0
    for seat in alive:
        state["chips"][seat] -= base
        state["paid"][seat] = base
        state["pot"] += base
    low, high = config.HITSTAY_LIMIT_RANGE
    state["limit"] = rng.randint(low, high)
    deck = build_deck(state["options"].get("deck", "standard"))
    rng.shuffle(deck)
    hands = []
    for seat in range(n):
        cards = [deck.pop() for _ in range(config.HITSTAY_HAND_SIZE)] if seat in alive else []
        hands.append({"cards": cards, "open": [], "chosen": seat not in alive})
    state["deck"] = deck
    state["hands"] = hands
    state["phase"] = "reveal"
    state["folded"] = []
    state["stayed"] = []
    state["bet"] = [0] * n
    state["stake"] = 0
    state["acted"] = []
    state["log"] = []
    _log(state, None, f"{state['round']}라운드 · 기본 베팅 {base}칩 · 한계 숫자 {state['limit']}")


def _finish(state: State) -> MoveResult:
    state["phase"] = "end"
    winner = active_seats(state)[0]
    ranking = [{"seat": winner, "place": 1, "chips": state["chips"][winner], "out": False}]

    def order(info: dict[str, int]) -> tuple[int, int]:
        return (info["round"], info["start_chips"])

    for info in sorted(state["out_info"], key=order, reverse=True):
        better = sum(1 for other in state["out_info"] if order(other) > order(info))
        ranking.append({"seat": info["seat"], "place": 2 + better, "chips": 0, "out": True})
    state["ranking"] = ranking
    return MoveResult(
        state=state, next_seat=None, finished=True, winner_seat=winner, reason=REASON_LAST
    )


def _validate_bet(state: State, seat: int, move: Move) -> str | None:
    kind = move["type"]
    to_call = state["stake"] - state["bet"][seat]
    if kind == "check" and to_call > 0:
        return "맞춰야 할 칩이 있어 체크할 수 없습니다."
    if kind == "call" and to_call == 0:
        return "맞출 칩이 없습니다. 체크해 주세요."
    if kind == "raise":
        amount = move.get("amount")
        if type(amount) is not int or amount < 1:
            return "올릴 칩 수가 올바르지 않습니다."
        if state["paid"][seat] + to_call + amount > state["cap"]:
            return f"상한({state['cap']}칩)을 넘어 레이즈할 수 없습니다."
    return None


def _pay(state: State, seat: int, amount: int) -> None:
    state["chips"][seat] -= amount
    state["bet"][seat] += amount
    state["paid"][seat] += amount
    state["pot"] += amount


def _betting_done(state: State) -> bool:
    """마지막 레이즈 이후 폴드하지 않은 모두가 행동했고 금액이 같다 (HS-08)."""
    return all(s in state["acted"] and state["bet"][s] == state["stake"] for s in live_seats(state))


def _next_bettor(state: State, after: int) -> int:
    pending = [
        s for s in live_seats(state) if s not in state["acted"] or state["bet"][s] != state["stake"]
    ]
    return _next_in(state, after, pending)


def _hit_waiting(state: State) -> list[int]:
    return [s for s in live_seats(state) if s not in state["stayed"]]


def _clockwise_from(state: State, start: int) -> list[int]:
    n = state["players"]
    return [(start + k) % n for k in range(n)]


def _first_from_lead(state: State, candidates: list[int]) -> int:
    return next(s for s in _clockwise_from(state, state["lead_seat"]) if s in candidates)


def _next_in(state: State, after: int, candidates: list[int]) -> int:
    """`after` 다음 좌석부터 시계 방향으로 `candidates` 중 첫 좌석 (한 바퀴 돌면 자기 자신)."""
    n = state["players"]
    return next((after + k) % n for k in range(1, n + 1) if (after + k) % n in candidates)


def _log(state: State, seat: int | None, text: str) -> None:
    state["log"].append({"seat": seat, "text": text})
