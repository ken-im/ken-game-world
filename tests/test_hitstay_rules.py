from __future__ import annotations

import copy
import json
import random
from collections import Counter

import pytest

from kgw import config
from kgw.games.base import MoveResult, State
from kgw.games.hitstay.rules import (
    HitStayRules,
    base_bet_for,
    build_deck,
    legal_actions,
    rank_key,
    split_pot,
    visible_state,
)

START = config.HITSTAY_START_CHIPS


def new_game(players: int = 3, seed: int = 1, **options: object) -> tuple[HitStayRules, State]:
    rules = HitStayRules(players, rng=random.Random(seed))
    state = rules.initial_state_with({"time_limit": 0, "deck": "standard", **options})
    return rules, state


def play(rules: HitStayRules, state: State, seat: int, kind: str, **extra: object) -> MoveResult:
    move = {"type": kind, **extra}
    error = rules.validate_move(state, seat, move)
    assert error is None, error
    return rules.apply_move(state, seat, move)


def reveal_all(rules: HitStayRules, state: State) -> MoveResult:
    result = None
    for seat in rules.simultaneous_seats(state):
        result = play(rules, state, seat, "reveal", card=0)
        state = result.state
    assert result is not None
    return result


def set_lead(state: State, lead: int) -> None:
    state["lead_seat"] = lead


def total_chips(state: State) -> int:
    return sum(state["chips"]) + state["pot"]


# --- 덱, 기본 베팅, 판정 도우미 ----------------------------------------------------------


@pytest.mark.parametrize("kind", ["standard", "minus3"])
def test_deck_has_35_cards(kind: str) -> None:
    deck = build_deck(kind)
    assert len(deck) == 35
    counts = Counter(deck)
    assert counts[1] == 7 and counts[7] == 1
    if kind == "standard":
        assert (counts[-1], counts[-3]) == (7, 0)
    else:
        assert (counts[-1], counts[-3]) == (6, 1)


def test_unknown_deck_uses_standard() -> None:
    assert sorted(build_deck("weird")) == sorted(build_deck("standard"))


def test_base_bet_rises_every_three_rounds() -> None:
    assert [base_bet_for(r) for r in range(1, 8)] == [1, 1, 1, 2, 2, 2, 3]


def test_rank_key_prefers_close_then_more_cards_and_any_safe_over_bust() -> None:
    limit = 9
    assert rank_key(9, 3, limit) < rank_key(8, 5, limit)
    assert rank_key(8, 4, limit) < rank_key(8, 3, limit)
    assert rank_key(2, 3, limit) < rank_key(10, 3, limit)  # 버스트하지 않으면 항상 앞선다
    assert rank_key(10, 3, limit) < rank_key(12, 5, limit)  # 전원 버스트: 적게 넘은 쪽


def test_split_pot_gives_remainder_from_lead() -> None:
    assert split_pot(7, [2, 0]) == {2: 4, 0: 3}
    assert split_pot(9, [1, 2, 0]) == {1: 3, 2: 3, 0: 3}


# --- 라운드 시작 ------------------------------------------------------------------------


def test_round_start_collects_base_bet_and_deals() -> None:
    rules, state = new_game(4)
    assert state["round"] == 1
    assert state["phase"] == "reveal"
    assert state["chips"] == [START - 1] * 4
    assert state["pot"] == 4
    assert state["cap"] == START
    low, high = config.HITSTAY_LIMIT_RANGE
    assert low <= state["limit"] <= high
    assert all(len(h["cards"]) == 3 for h in state["hands"])
    assert len(state["deck"]) == 35 - 12
    assert rules.simultaneous_seats(state) == [0, 1, 2, 3]


def test_dice_covers_whole_range() -> None:
    seen = {new_game(2, seed=seed)[1]["limit"] for seed in range(200)}
    assert seen == set(range(5, 13))


def test_minus3_deck_option_is_used() -> None:
    _, state = new_game(2, deck="minus3")
    cards = state["deck"] + [c for h in state["hands"] for c in h["cards"]]
    assert Counter(cards)[-3] == 1 and Counter(cards)[-1] == 6


def test_reveal_is_simultaneous_and_once() -> None:
    rules, state = new_game(3)
    result = play(rules, state, 2, "reveal", card=1)
    assert result.next_seat is None
    state = result.state
    assert rules.simultaneous_seats(state) == [0, 1]
    assert rules.validate_move(state, 2, {"type": "reveal", "card": 0}) is not None
    assert rules.validate_move(state, 0, {"type": "reveal", "card": 3}) is not None
    assert rules.validate_move(state, 0, {"type": "check"}) is not None
    state = play(rules, state, 0, "reveal", card=0).state
    result = play(rules, state, 1, "reveal", card=2)
    assert result.state["phase"] == "bet1"
    assert result.next_seat == result.state["lead_seat"]
    assert result.state["hands"][1]["open"] == [2]


def test_input_state_is_not_changed() -> None:
    rules, state = new_game(3)
    before = copy.deepcopy(state)
    play(rules, state, 0, "reveal", card=0)
    assert state == before


# --- 베팅 ------------------------------------------------------------------------------


def betting_game(players: int = 3, lead: int = 0) -> tuple[HitStayRules, State]:
    rules, state = new_game(players)
    set_lead(state, lead)
    state = reveal_all(rules, state).state
    assert state["phase"] == "bet1"
    return rules, state


def test_check_call_raise_rules() -> None:
    rules, state = betting_game()
    assert rules.validate_move(state, 0, {"type": "call"}) is not None  # 맞출 칩이 없다
    result = play(rules, state, 0, "raise", amount=3)
    state = result.state
    assert (state["stake"], state["pot"], state["chips"][0]) == (3, 6, START - 4)
    assert result.next_seat == 1
    assert rules.validate_move(state, 1, {"type": "check"}) is not None
    assert legal_actions(state, 1)["call"] == 3
    state = play(rules, state, 1, "call").state
    result = play(rules, state, 2, "call")
    assert result.state["phase"] == "hit"
    assert result.state["pot"] == 12


def test_raise_cannot_exceed_cap() -> None:
    rules, state = betting_game()
    state["cap"] = 5  # 기본 베팅 1칩을 이미 냈으므로 최대 4칩까지
    assert legal_actions(state, 0)["raise_max"] == 4
    assert rules.validate_move(state, 0, {"type": "raise", "amount": 5}) is not None
    assert rules.validate_move(state, 0, {"type": "raise", "amount": 0}) is not None
    state = play(rules, state, 0, "raise", amount=2).state
    assert legal_actions(state, 1)["raise_max"] == 2
    assert rules.validate_move(state, 1, {"type": "raise", "amount": 3}) is not None
    state = play(rules, state, 1, "raise", amount=2).state
    assert legal_actions(state, 2)["raise_max"] == 0


def test_betting_continues_after_a_reraise() -> None:
    rules, state = betting_game()
    state = play(rules, state, 0, "check").state
    state = play(rules, state, 1, "raise", amount=2).state
    state = play(rules, state, 2, "call").state
    result = play(rules, state, 0, "raise", amount=1)
    assert result.next_seat == 1  # 0이 다시 올렸으므로 1, 2가 한 번 더 행동한다
    state = play(rules, result.state, 1, "call").state
    result = play(rules, state, 2, "call")
    assert result.state["phase"] == "hit"


def test_all_check_ends_betting() -> None:
    rules, state = betting_game(lead=1)
    state = play(rules, state, 1, "check").state
    state = play(rules, state, 2, "check").state
    result = play(rules, state, 0, "check")
    assert result.state["phase"] == "hit"
    assert result.next_seat == 1


def test_everyone_folds_in_first_betting() -> None:
    rules, state = betting_game()
    state = play(rules, state, 0, "raise", amount=2).state
    state = play(rules, state, 1, "fold").state
    result = play(rules, state, 2, "fold")
    state = result.state
    assert state["round"] == 2
    assert state["last_round"]["gains"] == {"0": 5}
    assert state["last_round"]["shown"] == {}
    assert state["lead_seat"] == 1
    assert state["chips"] == [START - 3 + 5 - 1, START - 1 - 1, START - 1 - 1]
    assert total_chips(state) == START * 3


def test_folded_player_cannot_act() -> None:
    rules, state = betting_game()
    state = play(rules, state, 0, "fold").state
    assert rules.validate_move(state, 0, {"type": "check"}) is not None
    assert legal_actions(state, 0)["fold"] is False


# --- HIT / STAY ------------------------------------------------------------------------


def hit_game(players: int = 3) -> tuple[HitStayRules, State]:
    rules, state = betting_game(players)
    for seat in range(players):
        state = play(rules, state, seat, "check").state
    assert state["phase"] == "hit"
    return rules, state


def test_hit_reveals_card_and_stay_is_final() -> None:
    rules, state = hit_game()
    state["deck"].append(4)
    result = play(rules, state, 0, "hit")
    state = result.state
    assert state["hands"][0]["cards"][-1] == 4
    assert 3 in state["hands"][0]["open"]
    assert result.next_seat == 1
    state = play(rules, state, 1, "stay").state
    result = play(rules, state, 2, "stay")
    assert result.next_seat == 0  # 1, 2는 STAY했으므로 0만 다시
    state = result.state
    assert rules.validate_move(state, 1, {"type": "hit"}) is not None
    state = play(rules, state, 0, "hit").state
    result = play(rules, state, 0, "stay")
    assert result.state["phase"] == "bet2"


def test_can_hit_after_bust() -> None:
    rules, state = hit_game(2)
    state["limit"] = 5
    state["hands"][0]["cards"] = [7, 6, 5]
    assert rules.validate_move(state, 0, {"type": "hit"}) is None


def test_empty_deck_moves_to_second_betting() -> None:
    rules, state = hit_game()
    state["deck"] = [2]
    result = play(rules, state, 0, "hit")
    assert result.state["phase"] == "bet2"
    assert result.next_seat == 0


# --- 쇼다운 ----------------------------------------------------------------------------


def showdown_game(hands: list[list[int]], limit: int, lead: int = 0) -> tuple[HitStayRules, State]:
    """2차 베팅에서 모두 체크하기 직전 상태."""
    rules, state = new_game(len(hands))
    set_lead(state, lead)
    state = reveal_all(rules, state).state
    for seat in _order(state):
        state = play(rules, state, seat, "check").state
    for seat in _order(state):
        state = play(rules, state, seat, "stay").state
    assert state["phase"] == "bet2"
    for seat, cards in enumerate(hands):
        state["hands"][seat]["cards"] = cards
    state["limit"] = limit
    return rules, state


def _order(state: State) -> list[int]:
    n = state["players"]
    return [(state["lead_seat"] + k) % n for k in range(n)]


def finish_round(rules: HitStayRules, state: State) -> State:
    for seat in _order(state):
        state = play(rules, state, seat, "check").state
    return state


def test_closest_without_going_over_wins() -> None:
    rules, state = showdown_game([[3, 4, 1], [5, 3, 2], [2, 2, -1]], limit=9)
    state = finish_round(rules, state)
    last = state["last_round"]
    assert last["gains"] == {"0": 3}
    assert last["shown"]["1"] == {"cards": [5, 3, 2], "total": 10}
    assert state["round"] == 2


def test_tie_goes_to_more_cards() -> None:
    rules, state = showdown_game([[3, 4, 1], [2, 2, 1, 3]], limit=9)
    state = finish_round(rules, state)
    assert state["last_round"]["gains"] == {"1": 2}


def test_full_tie_splits_with_remainder_from_lead() -> None:
    rules, state = showdown_game([[4, 4, 1], [5, 3, 1], [7, 1, 1]], limit=9, lead=1)
    state["pot"] = 7
    state["chips"] = [START * 3 - 7 - 2 * (START - 1), START - 1, START - 1]
    state = finish_round(rules, state)
    assert state["last_round"]["gains"] == {"1": 3, "2": 2, "0": 2}


def test_all_bust_least_over_wins() -> None:
    rules, state = showdown_game([[7, 6, 5], [6, 5, 1]], limit=5)
    state = finish_round(rules, state)
    assert state["last_round"]["gains"] == {"1": 2}


def test_minus3_card_lowers_the_total() -> None:
    rules, state = showdown_game([[7, 4, -3], [7, 3, 1]], limit=8)
    state = finish_round(rules, state)
    assert state["last_round"]["gains"] == {"0": 2}
    assert state["last_round"]["shown"]["0"]["total"] == 8


def test_fold_in_second_betting_wins_immediately() -> None:
    rules, state = showdown_game([[1, 1, 1], [7, 6, 5]], limit=9)
    state = play(rules, state, 0, "raise", amount=1).state
    state = play(rules, state, 1, "fold").state
    assert state["last_round"]["gains"] == {"0": 3}
    assert state["last_round"]["shown"] == {}


# --- 탈락과 종료 ------------------------------------------------------------------------


def test_zero_chips_eliminates_and_last_one_wins() -> None:
    rules, state = showdown_game([[4, 4, 1], [7, 6, 5], [7, 6, 4]], limit=9)
    state["chips"] = [10, 0, 0]  # 1, 2는 기본 베팅으로 남은 칩을 모두 냈다
    state = finish_round(rules, state)
    assert state["phase"] == "end"
    assert state["ranking"][0] == {"seat": 0, "place": 1, "chips": 13, "out": False}
    assert [r["place"] for r in state["ranking"]] == [1, 2, 2]  # 같은 라운드, 시작 칩 같음


def test_lead_skips_eliminated_seats() -> None:
    rules, state = showdown_game([[7, 6, 5], [4, 4, 1], [7, 6, 4], [7, 6, 3]], limit=9)
    state["chips"][0] = 0
    state = finish_round(rules, state)
    assert state["out"] == [0]
    assert state["round"] == 2
    assert state["lead_seat"] == 1
    assert state["hands"][0]["cards"] == []
    assert rules.simultaneous_seats(state) == [1, 2, 3]


def test_ranking_uses_round_then_start_chips() -> None:
    rules, state = new_game(3)
    state["round_chips"] = [30, 5, 9]
    state = rules.eliminate(state, 1, current_seat=None).state  # 같은 라운드에 1이 먼저 빠짐
    ranking = rules.eliminate(state, 2, current_seat=None).state["ranking"]
    assert [(r["seat"], r["place"]) for r in ranking] == [(0, 1), (2, 2), (1, 3)]


def test_eliminate_during_betting_continues_with_others() -> None:
    rules, state = betting_game(4)
    state = play(rules, state, 0, "raise", amount=2).state
    result = rules.eliminate(state, 1, current_seat=1)
    state = result.state
    assert result.next_seat == 2
    assert state["out"] == [1] and state["chips"][1] == 0
    assert state["pot"] == 6  # 1이 낸 기본 베팅은 팟에 남는다


def test_eliminate_leaving_one_in_round_settles() -> None:
    rules, state = betting_game(3)
    state = play(rules, state, 0, "fold").state
    result = rules.eliminate(state, 1, current_seat=1)
    assert result.state["round"] == 2
    assert result.state["last_round"]["gains"] == {"2": 3}


def test_eliminate_during_reveal_starts_betting_when_others_chose() -> None:
    rules, state = new_game(3)
    state = play(rules, state, 0, "reveal", card=0).state
    state = play(rules, state, 1, "reveal", card=0).state
    result = rules.eliminate(state, 2, current_seat=None)
    assert result.state["phase"] == "bet1"
    assert result.next_seat is not None


def test_eliminate_to_last_player_finishes() -> None:
    rules, state = new_game(2)
    result = rules.eliminate(state, 1, current_seat=None)
    assert result.finished and result.winner_seat == 0
    assert result.state["chips"][0] == START - 1 + 2


# --- 자동 행동과 화면용 상태 ---------------------------------------------------------------


def test_auto_move() -> None:
    rules, state = new_game(3)
    assert rules.auto_move(state, 0)["type"] == "reveal"
    state = reveal_all(rules, state).state
    lead = state["lead_seat"]
    assert rules.auto_move(state, lead)["type"] == "check"
    state = play(rules, state, lead, "raise", amount=1).state
    assert rules.auto_move(state, (lead + 1) % 3)["type"] == "fold"


def test_visible_state_hides_other_hands_and_deck() -> None:
    rules, state = new_game(3)
    state = play(rules, state, 1, "reveal", card=2).state
    view = visible_state(state, 0)
    assert "deck" not in view and view["deck_count"] == len(state["deck"])
    assert view["hands"][0]["cards"] == state["hands"][0]["cards"]
    assert view["hands"][1]["cards"] == [None, None, None]  # 모두 고르기 전에는 보이지 않는다
    assert view["hands"][1]["chosen"] is True

    state = reveal_all(rules, state).state
    view = visible_state(state, 0)
    secret = state["hands"][1]["cards"]
    assert view["hands"][1]["cards"] == [None, None, secret[2]]
    outsider = visible_state(state, None)
    assert "round_chips" not in json.dumps(outsider)
    for hand, real in zip(outsider["hands"], state["hands"], strict=True):
        assert all(value is None or i in real["open"] for i, value in enumerate(hand["cards"]))


def test_random_games_finish_and_keep_chips() -> None:
    """무작위로 끝까지 두어도 예외가 없고 칩 총합이 보존된다."""
    for seed in range(200):
        players = 2 + seed % 5
        rng = random.Random(seed)
        rules, state = new_game(players, seed=seed)
        result = None
        for _ in range(20000):
            seats = rules.simultaneous_seats(state) or [result.next_seat]  # type: ignore[union-attr]
            seat = seats[0]
            move = _random_move(state, seat, rng)
            assert rules.validate_move(state, seat, move) is None, (seed, move)
            result = rules.apply_move(state, seat, move)
            state = result.state
            assert total_chips(state) == START * players
            if result.finished:
                break
        assert result is not None and result.finished, seed
        assert len(state["ranking"]) == players


def _random_move(state: State, seat: int, rng: random.Random) -> dict[str, object]:
    actions = legal_actions(state, seat)
    if actions["reveal"]:
        return {"type": "reveal", "card": rng.randrange(3)}
    if actions["hit"]:
        return {"type": rng.choice(["hit", "stay", "stay"])}
    choices = ["fold"] + (["check"] * 3 if actions["check"] else ["call"] * 3)
    if actions["raise_max"]:
        choices += ["raise"] * 2
    kind = rng.choice(choices)
    if kind == "raise":
        return {"type": "raise", "amount": rng.randint(1, actions["raise_max"])}
    return {"type": kind}
