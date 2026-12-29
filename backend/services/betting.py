"""Turn a consensus into at most one simulated bet per event."""

import math

from backend.schemas import Consensus, Decision, MarketEvent, Order


def trading_fee(contracts: int, price: float, multiplier: float = 1) -> float:
    """Kalshi taker fee, 7% of price * (1 - price) per contract, rounded up to $0.0001."""
    raw = 0.07 * multiplier * contracts * price * (1 - price)
    return math.ceil(round(raw * 10_000, 6)) / 10_000


def decide(
    event: MarketEvent, consensus: Consensus, *, stake: float, min_edge: float, min_confidence: float
) -> tuple[list[Decision], list[Order]]:
    options = []
    for o in event.outcomes:
        p = consensus.probabilities[o.ticker]
        sides = []
        for side, win, ask in (("YES", p, o.yes_ask), ("NO", 1 - p, o.no_ask)):
            if 0 < ask < 1:  # 0 or 1 means nobody is offering that side
                sides.append((win - ask - trading_fee(1, ask, event.fee_multiplier), side, ask))
        options.append((o, max(sides) if sides else None))

    priced = [(best, o.ticker) for o, best in options if best]
    top = max(priced)[1] if priced else None
    decisions, orders = [], []
    for o, best in options:
        def passed(reason: str, edge: float = 0.0, ticker: str = o.ticker) -> Decision:
            return Decision(ticker=ticker, recommendation="PASS", edge=edge, expected_value=0, reason=reason)

        if not best:
            decisions.append(passed("No price available"))
            continue
        edge, side, ask = best
        contracts = math.floor(stake / (ask + trading_fee(1, ask, event.fee_multiplier)))
        if edge < min_edge:
            decisions.append(passed(f"Edge {edge:+.1%} after fees is below {min_edge:.0%}", edge))
        elif consensus.confidence < min_confidence:
            decisions.append(passed(f"Members disagree too much (spread {consensus.spread:.0%})", edge))
        elif o.ticker != top:
            decisions.append(passed("A better bet exists on this event", edge))
        elif contracts < 1:
            decisions.append(passed("Stake is too small for one contract", edge))
        else:
            fee = trading_fee(contracts, ask, event.fee_multiplier)
            win = edge + ask + trading_fee(1, ask, event.fee_multiplier)
            cost = contracts * ask + fee
            orders.append(Order(ticker=o.ticker, side=side, contracts=contracts, price=ask, fee=fee, cost=cost))
            decisions.append(
                Decision(
                    ticker=o.ticker, recommendation=f"BUY_{side}", edge=edge, expected_value=contracts * win - cost,
                    reason=f"Council {win:.0%} for {side}, price {ask:.0%}",
                )
            )
    return decisions, orders


def settle(order: Order, settlement_value: float) -> float:
    """Profit or loss once the market settles; handles fair-price settlements."""
    payout = settlement_value if order.side == "YES" else 1 - settlement_value
    return order.contracts * payout - order.cost
