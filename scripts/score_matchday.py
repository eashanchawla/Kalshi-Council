"""Score stored match forecasts against what happened, next to Kalshi's price at forecast time.

Usage: python -m scripts.score_matchday BOARD.json OUT.json   (run `python -m backend.cli results` first)
"""

import json
import math
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_engine
from backend.models import Prediction
from backend.services.market_fetcher import KalshiClient
from backend.services.store import load


def clip(p):
    return min(max(p, 1e-4), 1 - 1e-4)


def main():
    with Session(get_engine()) as session:
        records = [load(p) for p in session.scalars(select(Prediction))]
    scores, matches, waiting = {}, [], []
    for r in records:
        won = {x.ticker: x.settlement_value for x in r.results}
        if len(won) < len(r.event.outcomes):
            waiting.append(r.event.title)
            continue
        market = {o.ticker: (o.yes_bid + o.yes_ask) / 2 for o in r.event.outcomes}
        total = sum(market.values())
        forecasts = {"Kalshi price": {t: p / total for t, p in market.items()}, "Council": r.consensus.probabilities}
        # Keyed by model, since personas swap models between runs.
        forecasts |= {a.model_id: a.probabilities for a in r.analyses if a.status == "ok"}
        winner = max(won, key=won.get)
        row = {"title": r.event.title, "winner": next(o.name for o in r.event.outcomes if o.ticker == winner),
               "chance_given_to_winner": {}}
        for name, p in forecasts.items():
            row["chance_given_to_winner"][name] = round(p[winner], 4)
            scores.setdefault(name, []).append(
                (-math.log(clip(p[winner])), sum((p[t] - won[t]) ** 2 for t in won), max(p, key=p.get) == winner))
        row["orders"] = [{**o.model_dump(), "pnl": next(x.pnl for x in r.results if x.ticker == o.ticker)}
                         for o in r.orders]
        matches.append(row)
    table = {n: {"matches": len(v), "log_loss": sum(x[0] for x in v) / len(v), "brier": sum(x[1] for x in v) / len(v),
                 "favourite_won": sum(x[2] for x in v)} for n, v in scores.items()}

    goals = {}
    client = KalshiClient(retries=10)
    for b in json.loads(Path(sys.argv[1]).read_text())["matches"]:
        for m in b["markets"][3:]:
            settled = client.get_settlement(m["ticker"])
            if settled is None:
                waiting.append(f"{b['title']} ({m['name']})")
                continue
            y = settled[0]
            for name, p in (("Goals model", m["model"]), ("Kalshi price", (m["bid"] + m["ask"]) / 2)):
                goals.setdefault(m["name"], {}).setdefault(name, []).append(
                    (-math.log(clip(p if y else 1 - p)), (p - y) ** 2, y))
    goals = {k: {n: {"matches": len(v), "log_loss": sum(x[0] for x in v) / len(v),
                     "brier": sum(x[1] for x in v) / len(v), "happened": sum(x[2] for x in v)}
                 for n, v in names.items()} for k, names in goals.items()}
    out = {"waiting": waiting, "match_result": table, "goals": goals, "matches": matches}
    Path(sys.argv[2]).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
