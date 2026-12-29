"""Statistical goals model for football: a non-LLM voice on the council.

Dixon-Coles: each team has an attack and a defence rating, goals are Poisson,
and recent matches count for more. Second-tier matches are included so promoted
teams have a history; two league parameters measure the gap between divisions.
"""

from __future__ import annotations

import csv
import json
import re
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson

MODEL_ID = "stats/dixon-coles-v1"
DATA_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/en.{tier}.json"

# Chosen by walk-forward log loss on 2025-26 only (scripts/backtest_goals_model.py).
HALF_LIFE_DAYS = 180.0
RIDGE = 1.0
MAX_GOALS = 12


@dataclass(frozen=True)
class Match:
    day: date
    home: str
    away: str
    home_goals: int
    away_goals: int
    tier: int
    season: str


@dataclass(frozen=True)
class Forecast:
    home: float
    draw: float
    away: float
    home_goals: float
    away_goals: float
    scores: np.ndarray = field(repr=False, compare=False)  # [home goals, away goals] -> probability

    def over(self, line: float) -> float:
        """Probability of more than `line` total goals."""
        x, y = np.indices(self.scores.shape)
        return float(self.scores[x + y > line].sum())

    @property
    def both_score(self) -> float:
        return float(self.scores[1:, 1:].sum())


def normalise(name: str) -> str:
    name = name.replace("&", "and")
    name = re.sub(r"\b(A?FC)\b", "", name)
    return re.sub(r"\s+", " ", name).strip()


def match_team(name: str, known: set[str]) -> str:
    """Map a short name ("Tottenham") to the one team it can mean, or fail."""
    target = normalise(name).lower()
    exact = [k for k in known if k.lower() == target]
    hits = exact or [k for k in known if k.lower().startswith(target + " ")]
    if len(hits) != 1:
        raise ValueError(f"Cannot identify team {name!r}: candidates {sorted(hits)}")
    return hits[0]


def parse_season(raw: dict, tier: int, season: str) -> list[Match]:
    matches = []
    for m in raw["matches"]:
        score = m.get("score")
        full_time = score.get("ft") if isinstance(score, dict) else score
        if not full_time:
            continue
        matches.append(
            Match(
                date.fromisoformat(m["date"]),
                normalise(m["team1"]),
                normalise(m["team2"]),
                int(full_time[0]),
                int(full_time[1]),
                tier,
                season,
            )
        )
    return matches


def load_matches(seasons: list[str], cache_dir: Path | None = None) -> list[Match]:
    matches: list[Match] = []
    for season in seasons:
        for tier in (1, 2):
            cached = cache_dir / f"{season}.{tier}.json" if cache_dir else None
            if cached and cached.exists():
                raw = json.loads(cached.read_text())
            else:
                url = DATA_URL.format(season=season, tier=tier)
                with urllib.request.urlopen(url, timeout=30) as response:
                    raw = json.load(response)
            matches += parse_season(raw, tier, season)
    return sorted(matches, key=lambda m: m.day)


def read_matches(path: Path) -> list[Match]:
    with path.open() as f:
        return [
            Match(date.fromisoformat(r["day"]), r["home"], r["away"], int(r["home_goals"]), int(r["away_goals"]),
                  int(r["tier"]), r["season"])
            for r in csv.DictReader(f)
        ]


class GoalsModel:
    def __init__(self, half_life_days: float = HALF_LIFE_DAYS, ridge: float = RIDGE):
        self.half_life_days = half_life_days
        self.ridge = ridge

    def fit(self, matches: list[Match], as_of: date) -> GoalsModel:
        """Fit on matches strictly before `as_of`, so a backtest cannot peek."""
        past = [m for m in matches if m.day < as_of]
        if not past:
            raise ValueError("No matches before the forecast date")
        self.last_match = max(m.day for m in past)
        self.teams = {t: i for i, t in enumerate(sorted({x for m in past for x in (m.home, m.away)}))}
        n = len(self.teams)
        home = np.array([self.teams[m.home] for m in past])
        away = np.array([self.teams[m.away] for m in past])
        hg = np.array([m.home_goals for m in past], float)
        ag = np.array([m.away_goals for m in past], float)
        age = np.array([(as_of - m.day).days for m in past], float)
        weight = 0.5 ** (age / self.half_life_days)

        # Teams whose history is mostly second-tier are shrunk towards that
        # division's own average rather than the top flight's.
        share = np.zeros((2, n))
        for h, a, m, w in zip(home, away, past, weight, strict=True):
            share[m.tier - 1, h] += w
            share[m.tier - 1, a] += w
        lower = share[1] / share.sum(axis=0)

        def unpack(p):
            attack = p[4 : 4 + n] + p[2] * lower
            defence = p[4 + n :] + p[3] * lower
            return p[0], p[1], attack, defence

        def objective(p):
            base, home_adv, attack, defence = unpack(p)
            log_h = base + home_adv + attack[home] - defence[away]
            log_a = base + attack[away] - defence[home]
            lam, mu = np.exp(log_h), np.exp(log_a)
            deviations = p[4:]
            loss = np.sum(weight * (lam - hg * log_h + mu - ag * log_a))
            loss += self.ridge * np.sum(deviations**2)
            dh, da = weight * (lam - hg), weight * (mu - ag)
            g_att = np.bincount(home, dh, n) + np.bincount(away, da, n)
            g_def = -np.bincount(away, dh, n) - np.bincount(home, da, n)
            grad = np.concatenate(
                [[np.sum(dh + da), np.sum(dh), g_att @ lower, g_def @ lower],
                 g_att + 2 * self.ridge * deviations[:n],
                 g_def + 2 * self.ridge * deviations[n:]]
            )
            return loss, grad

        result = minimize(objective, np.zeros(4 + 2 * n), jac=True, method="L-BFGS-B",
                          options={"maxiter": 2000})
        if not result.success:
            raise RuntimeError(f"Goals model did not converge: {result.message}")
        self.base, self.home_adv, self.attack, self.defence = unpack(result.x)

        # Dixon-Coles correction for low scores, fitted with ratings held fixed.
        lam = np.exp(self.base + self.home_adv + self.attack[home] - self.defence[away])
        mu = np.exp(self.base + self.attack[away] - self.defence[home])
        self.rho = min(
            np.linspace(-0.15, 0.1, 51),
            key=lambda r: -np.sum(weight * np.log(self._tau(hg, ag, lam, mu, r))),
        )
        return self

    @staticmethod
    def _tau(x, y, lam, mu, rho):
        return np.select(
            [(x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)],
            [1 - lam * mu * rho, 1 + lam * rho, 1 + mu * rho, 1 - rho],
            default=1.0,
        )

    def forecast(self, home: str, away: str) -> Forecast:
        known = set(self.teams)
        h, a = self.teams[match_team(home, known)], self.teams[match_team(away, known)]
        lam = float(np.exp(self.base + self.home_adv + self.attack[h] - self.defence[a]))
        mu = float(np.exp(self.base + self.attack[a] - self.defence[h]))
        goals = np.arange(MAX_GOALS + 1)
        x, y = np.meshgrid(goals, goals, indexing="ij")
        grid = np.outer(poisson.pmf(goals, lam), poisson.pmf(goals, mu)) * self._tau(x, y, lam, mu, self.rho)
        grid /= grid.sum()
        return Forecast(
            float(np.tril(grid, -1).sum()), float(np.trace(grid)), float(np.triu(grid, 1).sum()), lam, mu, grid
        )
