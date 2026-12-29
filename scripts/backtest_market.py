"""Does the goals model know anything Kalshi's prices do not?

Reads data/epl_prices.csv (bid and ask at least 2 hours before each kick-off, with
the result) and compares walk-forward model forecasts with the market's.
Usage: python -m scripts.backtest_market [OUT.json]
"""

import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from multiprocessing import get_context
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402

from backend.services.betting import trading_fee  # noqa: E402
from backend.services.football_model import GoalsModel, read_matches  # noqa: E402

DATA = Path(__file__).parent.parent / "data/epl_prices.csv"
KINDS = {"result": ["home", "draw", "away"], "over_2.5": ["over_2.5"], "both_score": ["both_score"]}
TEST_FROM = date(2026, 8, 1)
RNG = np.random.default_rng(7)


def forecast_day(args):
    matches, day, pairs = args
    model = GoalsModel().fit(matches, day)
    out = {}
    for pair in pairs:
        f = model.forecast(*pair)
        out[(day, *pair)] = {"home": f.home, "draw": f.draw, "away": f.away, "over_2.5": f.over(2.5),
                             "both_score": f.both_score}
    return out


def interval(values, clusters=2000):
    values = np.asarray(values)
    means = values[RNG.integers(0, len(values), (clusters, len(values)))].mean(axis=1)
    return [float(values.mean()), *map(float, np.percentile(means, [2.5, 97.5]))]


def log_loss(p, y):
    """Per match. Multi-outcome questions score the outcome that happened; yes/no ones score both sides."""
    p = np.clip(p, 1e-4, 1 - 1e-4)
    if p.shape[1] == 1:
        return -(y * np.log(p) + (1 - y) * np.log(1 - p))[:, 0]
    return -np.log((p * y).sum(axis=1))


def bets(p, y, bid, ask, threshold, one_per_match=True):
    """Profit per dollar staked for each match where a side clears the threshold after fees."""
    returns = []
    for pi, yi, bi, ai in zip(p, y, bid, ask, strict=True):
        options = []
        for k in range(len(pi)):
            for win, price, won in ((pi[k], ai[k], yi[k]), (1 - pi[k], 1 - bi[k], 1 - yi[k])):
                if 0 < price < 1:
                    cost = price + trading_fee(100, price) / 100
                    options.append((win - cost, (won - cost) / cost))
        good = [o for o in options if o[0] >= threshold]
        if good:
            returns.append(max(good)[1])
    return returns


def analyse(rows, forecasts, kind):
    names = KINDS[kind]
    grouped = {}
    for r in rows:
        if r["outcome"] in names:
            grouped.setdefault((r["date"], r["home"], r["away"]), {})[r["outcome"]] = r
    keys = [k for k, v in sorted(grouped.items()) if len(v) == len(names)]
    get = lambda field: np.array([[float(grouped[k][n][field]) for n in names] for k in keys])  # noqa: E731
    bid, ask, y = get("yes_bid"), get("yes_ask"), get("happened")
    usable = ((ask > bid) & (ask < 1) & (bid > 0) & (ask - bid <= 0.05)).all(axis=1)
    model = np.array([[forecasts[(date.fromisoformat(k[0]), k[1], k[2])][n] for n in names] for k in keys])
    keys = [k for k, u in zip(keys, usable, strict=True) if u]
    bid, ask, y, model = bid[usable], ask[usable], y[usable], model[usable]
    market = (bid + ask) / 2
    if len(names) > 1:
        market = market / market.sum(axis=1, keepdims=True)
    test = np.array([date.fromisoformat(k[0]) >= TEST_FROM for k in keys])

    weights = np.linspace(0, 1, 21)
    curve = {part: [float(log_loss(w * model[m] + (1 - w) * market[m], y[m]).mean()) for w in weights]
             for part, m in (("earlier", ~test), ("this_season", test), ("all", test | ~test))}
    best = float(weights[int(np.argmin(curve["earlier"]))])
    blend = best * model + (1 - best) * market
    result = {
        "matches": len(keys), "matches_this_season": int(test.sum()),
        "log_loss": {
            part: {"model": float(log_loss(model[m], y[m]).mean()), "market": float(log_loss(market[m], y[m]).mean()),
                   "model_minus_market": interval(log_loss(model[m], y[m]) - log_loss(market[m], y[m]))}
            for part, m in (("earlier", ~test), ("this_season", test), ("all", test | ~test))
        },
        "blend": {"weights": weights.tolist(), "curve": curve, "chosen_on_earlier": best,
                  "this_season_minus_market": interval(
                      log_loss(blend[test], y[test]) - log_loss(market[test], y[test]))},
        "betting": [], "calibration": {},
    }
    for threshold in (0.0, 0.03, 0.05, 0.08, 0.12):
        r = bets(model, y, bid, ask, threshold)
        if len(r) >= 5:
            result["betting"].append({"threshold": threshold, "bets": len(r), "roi": interval(r), "returns": r})
    for name, p in (("model", model), ("market", market)):
        bins = []
        for low in np.arange(0, 1, 0.1):
            hit = (p >= low) & (p < low + 0.1)
            if hit.sum() >= 10:
                bins.append([float(p[hit].mean()), float(y[hit].mean()), int(hit.sum())])
        result["calibration"][name] = bins
    # When the model and the market disagree a lot, who is right?
    gaps = []
    for low, high in ((0.05, 0.10), (0.10, 1.0)):
        up, down = (model - market >= low) & (model - market < high), (market - model >= low) & (market - model < high)
        for name, hit in (("model higher", up), ("model lower", down)):
            if hit.sum() >= 10:
                gaps.append({"case": name, "from": low, "n": int(hit.sum()), "model": float(model[hit].mean()),
                             "market": float(market[hit].mean()), "actual": float(y[hit].mean())})
    result["disagreements"] = gaps
    return result


def main():
    rows = list(csv.DictReader(DATA.open()))
    matches = read_matches(DATA.parent / "matches.csv")
    fixtures = {}
    for r in rows:
        fixtures.setdefault(date.fromisoformat(r["date"]), set()).add((r["home"], r["away"]))
    forecasts = {}
    with ProcessPoolExecutor(mp_context=get_context("spawn")) as pool:
        for part in pool.map(forecast_day, [(matches, d, sorted(p)) for d, p in fixtures.items()], chunksize=8):
            forecasts |= part
    report = {kind: analyse(rows, forecasts, kind) for kind in KINDS}
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(report, indent=1))
    for kind, r in report.items():
        print(f"\n{kind}: {r['matches']} matches ({r['matches_this_season']} this season)")
        for part, v in r["log_loss"].items():
            d = v["model_minus_market"]
            print(f"  {part:<12} log-loss model {v['model']:.4f} market {v['market']:.4f} "
                  f"difference {d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]")
        b = r["blend"]
        d = b["this_season_minus_market"]
        print(f"  best model weight on earlier data {b['chosen_on_earlier']:.2f}; "
              f"this season blend - market {d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]")
        for x in r["betting"]:
            print("  bet when edge >= {:.0%}: {} bets, return per dollar {:+.1%} [{:+.1%}, {:+.1%}]".format(
                x["threshold"], x["bets"], *x["roi"]))
        for g in r["disagreements"]:
            print(f"  {g['case']} by {g['from']:.0%}+: n={g['n']} model {g['model']:.1%} market {g['market']:.1%} "
                  f"actual {g['actual']:.1%}")


if __name__ == "__main__":
    main()
