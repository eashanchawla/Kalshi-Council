"""Record outcomes of settled markets, for bets and passes alike.

Run once: python -m backend.workers.result_checker --once
"""

import argparse
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_engine, init_db
from backend.models import Prediction, PredictionOutcome, Result
from backend.schemas import Order
from backend.services import betting
from backend.services.interfaces import MarketSource
from backend.services.market_fetcher import KalshiClient

log = logging.getLogger(__name__)


def check_results(session: Session, source: MarketSource) -> int:
    waiting = session.scalars(
        select(PredictionOutcome)
        .join(Prediction)
        .where(Prediction.status == "complete", ~PredictionOutcome.result.has())
    ).all()
    recorded = 0
    for outcome in waiting:
        try:
            settled = source.get_settlement(outcome.market_ticker)
        except Exception:  # noqa: BLE001 - try this one again next time
            log.exception("Could not check %s", outcome.market_ticker)
            continue
        if settled is None:
            continue
        value, resolved_at = settled
        pnl = 0.0
        if o := outcome.order:
            order = Order(ticker=outcome.market_ticker, side=o.side, contracts=o.contracts, price=o.price,
                          fee=o.fee, cost=o.cost)
            pnl = betting.settle(order, value)
        outcome.result = Result(settlement_value=value, pnl=pnl, resolved_at=resolved_at)
        session.commit()
        recorded += 1
        log.info("%s settled at %.2f, P&L %+.2f", outcome.market_ticker, value, pnl)
    return recorded


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--minutes", type=float, default=30)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    init_db()
    while True:
        with Session(get_engine()) as session:
            log.info("Recorded %d results", check_results(session, KalshiClient()))
        if args.once:
            return
        time.sleep(args.minutes * 60)


if __name__ == "__main__":
    main()
