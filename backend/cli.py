"""Command line.

python -m backend.cli epl --date 2026-12-30 [--match "Fulham"] [--out predictions/]
python -m backend.cli import predictions/epl-2026-12-30.json
python -m backend.cli results
"""

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_engine, init_db
from backend.models import Prediction
from backend.schemas import PredictionRecord
from backend.services import epl, store
from backend.services.brokers.dry_run import DryRunBroker
from backend.services.football_model import GoalsModel
from backend.services.market_fetcher import KalshiClient
from backend.services.openrouter import OpenRouterClient
from backend.services.pipeline import predict
from backend.workers.result_checker import check_results


def show(r: PredictionRecord) -> str:
    lines = [f"\n{r.event.title}  ({r.event.starts_at:%a %d %b %H:%M} UTC)  [{r.status}]"]
    if r.error:
        lines.append(f"  {r.error}")
    if r.consensus:
        for o in r.event.outcomes:
            members = "  ".join(
                f"{a.probabilities[o.ticker]:4.0%}" if a.status == "ok" else "fail" for a in r.analyses
            )
            decision = next(d for d in r.decisions if d.ticker == o.ticker)
            lines.append(
                f"  {o.name:<20} council {r.consensus.probabilities[o.ticker]:4.0%}  market {o.yes_bid:.0%}-"
                f"{o.yes_ask:.0%}  [{members}]  {decision.recommendation}: {decision.reason}"
            )
        lines.append(f"  confidence {r.consensus.confidence:.0%}, cost ${r.cost_usd:.2f}")
    return "\n".join(lines)


def run_epl(args) -> None:
    settings, now = get_settings(), datetime.now(UTC)
    kalshi = KalshiClient()
    events = [
        e for e in kalshi.list_events(epl.GAME_SERIES)
        if e.starts_at.date() == args.date and e.starts_at > now
        and (not args.match or args.match.lower() in e.title.lower())
    ]
    if not events:
        raise SystemExit(f"No upcoming Premier League matches on {args.date}")
    model = GoalsModel().fit(epl.load_results(kalshi), args.date)
    llm, broker = OpenRouterClient(), DryRunBroker()
    init_db()
    spent, lock = 0.0, threading.Lock()

    def one(item):
        nonlocal spent
        rotation, event = item
        if spent >= settings.max_run_cost_usd:
            print(f"Skipped {event.title}: spending limit of ${settings.max_run_cost_usd:.2f} reached", flush=True)
            return None
        r = predict(event, llm=llm, broker=broker, settings=settings, now=datetime.now(UTC), rotation=rotation,
                    extra_member=lambda e: epl.goals_model_analysis(e, model))
        with lock:
            spent += r.cost_usd
            with Session(get_engine()) as session:
                r.id = store.save(session, r)
            print(show(r), flush=True)
        return r

    with ThreadPoolExecutor(4) as pool:
        records = [r for r in pool.map(one, enumerate(events)) if r]
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"epl-{args.date}{'-' + args.match.lower().replace(' ', '-') if args.match else ''}.json"
    path.write_text(json.dumps([r.model_dump(mode="json", exclude={"id"}) for r in records], indent=1) + "\n")
    print(f"\n{len(records)} predictions, ${spent:.2f} spent, simulated bets only. Saved to {path}")


def run_import(args) -> None:
    init_db()
    with Session(get_engine()) as session:
        for raw in json.loads(args.file.read_text()):
            record = PredictionRecord.model_validate(raw)
            known = session.scalar(
                select(Prediction.id).where(
                    Prediction.event_ticker == record.event.event_ticker, Prediction.created_at == record.created_at
                )
            )
            if known:
                print(f"Already stored: {record.event.title}")
            else:
                store.save(session, record)
                print(f"Imported: {record.event.title}")


def run_results(args) -> None:
    init_db()
    with Session(get_engine()) as session:
        print(f"{check_results(session, KalshiClient())} new results")
        total = 0.0
        for row in session.scalars(select(Prediction).order_by(Prediction.starts_at, Prediction.id)):
            r = store.load(row)
            if not r.results:
                continue
            names = {o.ticker: o.name for o in r.event.outcomes}
            won = ", ".join(names[x.ticker] for x in r.results if x.settlement_value == 1) or "no single winner"
            pnl = sum(x.pnl for x in r.results)
            total += pnl
            council = ", ".join(f"{names[t]} {p:.0%}" for t, p in r.consensus.probabilities.items())
            bet = f"P&L {pnl:+.2f}" if r.orders else "no bet"
            print(f"{r.event.title}: {won}. Council said {council}. {bet}")
        print(f"Simulated P&L: {total:+.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Kalshi Council (dry run only)")
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("epl", help="predict Premier League matches on a date")
    p.add_argument("--date", type=date.fromisoformat, required=True)
    p.add_argument("--match", help="only matches whose title contains this")
    p.add_argument("--out", type=Path, default=Path("predictions"))
    p.set_defaults(func=run_epl)
    p = commands.add_parser("import", help="load saved predictions into the database")
    p.add_argument("file", type=Path)
    p.set_defaults(func=run_import)
    p = commands.add_parser("results", help="check settled markets and show how predictions did")
    p.set_defaults(func=run_results)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
