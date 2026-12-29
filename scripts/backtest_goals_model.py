"""Walk-forward backtest: each matchday is predicted from earlier matches only.

Settings are picked on 2025-26; 2026-27 is the untouched test.
Usage: python -m scripts.backtest_goals_model [CACHE_DIR]
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

# One maths thread per process, or the workers fight over the CPU.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np  # noqa: E402

from backend.services.epl import load_results  # noqa: E402
from backend.services.football_model import HALF_LIFE_DAYS, RIDGE, GoalsModel  # noqa: E402
from backend.services.market_fetcher import KalshiClient  # noqa: E402

TUNE, TEST = "2025-26", "2026-27"
GRID = [(h, r) for h in (90, 180, 365) for r in (0.5, 1, 2, 4)]


def walk_forward(args):
    matches, season, half_life, ridge = args
    games = [m for m in matches if m.season == season and m.tier == 1]
    probs, outcomes = [], []
    for day in sorted({m.day for m in games}):
        model = GoalsModel(half_life, ridge).fit(matches, day)
        for m in (g for g in games if g.day == day):
            f = model.forecast(m.home, m.away)
            probs.append([f.home, f.draw, f.away])
            outcomes.append(0 if m.home_goals > m.away_goals else 1 if m.home_goals == m.away_goals else 2)
    return np.array(probs), np.array(outcomes)


def score(probs, outcomes) -> str:
    log_loss = -np.mean(np.log(probs[np.arange(len(outcomes)), outcomes]))
    brier = np.mean(np.sum((probs - np.eye(3)[outcomes]) ** 2, axis=1))
    accuracy = np.mean(probs.argmax(axis=1) == outcomes)
    return f"log-loss {log_loss:.4f}  brier {brier:.4f}  accuracy {accuracy:.3f}  n={len(outcomes)}"


def main():
    matches = load_results(KalshiClient(), Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    prior = [m for m in matches if m.tier == 1 and m.season < TUNE]
    sign = np.array([np.sign(m.home_goals - m.away_goals) for m in prior])
    base = np.array([np.mean(sign == s) for s in (1, 0, -1)])
    jobs = [(matches, TUNE, h, r) for h, r in GRID] + [(matches, TEST, HALF_LIFE_DAYS, RIDGE)]
    with ProcessPoolExecutor(mp_context=get_context("spawn")) as pool:
        *tuned, (p, o) = pool.map(walk_forward, jobs)
    for (h, r), result in zip(GRID, tuned, strict=True):
        print(f"{TUNE} half-life {h:>3} ridge {r:<3}  {score(*result)}")
    print(f"{TEST} model      {score(p, o)}")
    print(f"{TEST} base rates {score(np.tile(base, (len(o), 1)), o)}")


if __name__ == "__main__":
    main()
