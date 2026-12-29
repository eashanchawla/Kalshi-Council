"""Every goals-model question next to Kalshi's live prices for given days. Reads only; places nothing.

Usage: python -m scripts.live_board OUT.json 2026-12-29 2026-12-30
"""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from backend.services.betting import trading_fee
from backend.services.epl import CODES, GAME_SERIES
from backend.services.football_model import GoalsModel, read_matches
from backend.services.market_fetcher import KalshiClient


def main():
    days = [date.fromisoformat(d) for d in sys.argv[2:]]
    client = KalshiClient(retries=10)
    model = GoalsModel().fit(read_matches(Path(__file__).parent.parent / "data/matches.csv"), min(days))
    board = []
    for event in client.list_events(GAME_SERIES):
        if event.starts_at.date() not in days:
            continue
        suffix = event.event_ticker.split("-", 1)[1]
        sides = {o.ticker.split("-")[-1]: o for o in event.outcomes}
        home_code = next(c for c in sides if c != "TIE" and suffix[7:].startswith(c))
        away_code = next(c for c in sides if c not in ("TIE", home_code))
        f = model.forecast(CODES[home_code], CODES[away_code])
        rows = [(home_code, f.home, sides[home_code].ticker), ("Tie", f.draw, sides["TIE"].ticker),
                (away_code, f.away, sides[away_code].ticker), ("Over 2.5", f.over(2.5), f"KXEPLTOTAL-{suffix}-3"),
                ("Both score", f.both_score, f"KXEPLBTTS-{suffix}-BTTS")]
        markets = []
        for name, p, ticker in rows:
            m = client.get(f"markets/{ticker}")["market"]
            bid, ask = float(m["yes_bid_dollars"]), float(m["yes_ask_dollars"])
            if name == "Over 2.5" and m["floor_strike"] != 2.5:
                raise SystemExit(f"{ticker} asks about {m['floor_strike']} goals, not 2.5")
            markets.append({"name": name, "ticker": ticker, "model": p, "bid": bid, "ask": ask,
                            "edge_yes": p - ask - trading_fee(100, ask) / 100,
                            "edge_no": bid - p - trading_fee(100, 1 - bid) / 100})
        board.append({"title": event.title, "starts_at": event.starts_at.isoformat(), "home": home_code,
                      "away": away_code, "xg": [f.home_goals, f.away_goals],
                      "scores": f.scores[:7, :7].round(5).tolist(), "markets": markets})
    Path(sys.argv[1]).write_text(json.dumps({"read_at": datetime.now(UTC).isoformat(), "matches": board}, indent=1))
    for b in board:
        print(b["title"], b["starts_at"], f"xg {b['xg'][0]:.2f}-{b['xg'][1]:.2f}")
        for m in b["markets"]:
            print(f"   {m['name']:<10} model {m['model']:.0%} market {m['bid']:.0%}-{m['ask']:.0%} "
                  f"edge yes {m['edge_yes']:+.1%} no {m['edge_no']:+.1%}")


if __name__ == "__main__":
    main()
