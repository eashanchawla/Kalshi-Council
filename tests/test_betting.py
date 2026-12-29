from datetime import UTC, datetime

import pytest

from backend.schemas import Consensus, MarketEvent, Order, Outcome
from backend.services.betting import decide, settle, trading_fee

RULES = {"stake": 5, "min_edge": 0.05, "min_confidence": 0.5}


def binary(ask=0.50, no_ask=0.51):
    return MarketEvent(event_ticker="E", series_ticker="S", title="Q", category="Politics",
                       close_time=datetime(2027, 1, 1, tzinfo=UTC),
                       outcomes=[Outcome(ticker="T", name="Yes", yes_bid=1 - no_ask, yes_ask=ask, no_ask=no_ask)])


def view(p, confidence=1.0):
    return Consensus(probabilities={"T": p}, confidence=confidence, spread=0)


@pytest.mark.parametrize("p,expected", [(0.80, "BUY_YES"), (0.20, "BUY_NO"), (0.50, "PASS")])
def test_every_recommendation_is_reachable(p, expected):
    decisions, orders = decide(binary(), view(p), **RULES)
    assert decisions[0].recommendation == expected
    assert len(orders) == (expected != "PASS")


def test_fee_matches_kalshi_documented_example():
    # docs.kalshi.com fee rounding: model fee $0.00363825 on one contract at $0.055
    assert trading_fee(1, 0.055) == pytest.approx(0.0037)
    assert trading_fee(100, 0.5) == pytest.approx(1.75)


def test_fee_can_turn_an_edge_into_a_pass():
    # 5.5 points before fees, about 3.8 after
    assert decide(binary(), view(0.555), **RULES)[0][0].recommendation == "PASS"


def test_order_stays_within_stake_and_value_is_consistent():
    decisions, orders = decide(binary(), view(0.80), **RULES)
    order = orders[0]
    assert order.cost <= 5
    assert decisions[0].expected_value == pytest.approx(order.contracts * 0.80 - order.cost)


def test_low_confidence_passes():
    assert decide(binary(), view(0.80, confidence=0.4), **RULES)[0][0].recommendation == "PASS"


def test_no_offer_means_pass():
    assert decide(binary(ask=1, no_ask=1), view(0.8), **RULES)[0][0].recommendation == "PASS"


def test_at_most_one_bet_per_match(event):
    p = {o.ticker: v for o, v in zip(event.outcomes, (0.6, 0.2, 0.2), strict=True)}
    decisions, orders = decide(event, Consensus(probabilities=p, confidence=1, spread=0), **RULES)
    assert len(decisions) == 3
    assert len(orders) == 1


@pytest.mark.parametrize("side,value,expected", [
    ("YES", 1, 5.9), ("YES", 0, -4.1), ("NO", 1, -4.1), ("NO", 0, 5.9), ("YES", 0.4, -0.1),
])
def test_settlement(side, value, expected):
    order = Order(ticker="T", side=side, contracts=10, price=0.4, fee=0.1, cost=4.1)
    assert settle(order, value) == pytest.approx(expected)
