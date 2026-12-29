"""Premier League specifics: past results, and the goals model as a council member."""

import re
from datetime import date, datetime
from pathlib import Path

from backend.schemas import MarketEvent, MemberAnalysis
from backend.services import football_model as fm
from backend.services.market_fetcher import KalshiClient

GAME_SERIES = "KXEPLGAME"
SCORE_SERIES = "KXEPLSCORE"
SEASON = "2026-27"
SEASONS = ["2022-23", "2023-24", "2024-25", "2025-26", SEASON]
CODES = {
    "ARS": "Arsenal", "AVL": "Aston Villa", "BOU": "Bournemouth", "BRE": "Brentford",
    "BRI": "Brighton and Hove Albion", "CFC": "Chelsea", "COV": "Coventry City", "CRY": "Crystal Palace",
    "EVE": "Everton", "FUL": "Fulham", "HUL": "Hull City", "IPS": "Ipswich Town", "LEE": "Leeds United",
    "LFC": "Liverpool", "MCI": "Manchester City", "MUN": "Manchester United", "NEW": "Newcastle United",
    "NFO": "Nottingham Forest", "SUN": "Sunderland", "TOT": "Tottenham Hotspur",
}


def scores_from_markets(markets: list[dict], season_start: date) -> list[fm.Match]:
    """Read results from settled correct-score markets, e.g. KXEPLSCORE-26DEC27CRYARS-CRY1ARS1."""
    matches = []
    for m in markets:
        if m["result"] != "yes":
            continue
        _, event, score = m["ticker"].split("-")
        day = datetime.strptime(event[:7], "%y%b%d").date()
        found = re.fullmatch(r"([A-Z]{3})(\d+)([A-Z]{3})(\d+)", score)
        if day < season_start:
            continue
        if not found:
            raise ValueError(f"Unreadable score ticker {m['ticker']}")
        home, hg, away, ag = found.groups()
        matches.append(fm.Match(day, CODES[home], CODES[away], int(hg), int(ag), 1, SEASON))
    return matches


def load_results(client: KalshiClient, cache_dir: Path | None = None) -> list[fm.Match]:
    """Free season files, completed with Kalshi scores where those files lag."""
    matches = fm.load_matches(SEASONS, cache_dir)
    have = {(m.home, m.away) for m in matches if m.season == SEASON and m.tier == 1}
    markets = client.get_all("markets", "markets", series_ticker=SCORE_SERIES, status="settled", limit=1000)
    markets += client.get_all("historical/markets", "markets", series_ticker=SCORE_SERIES, limit=1000)
    extra = {(m.home, m.away): m for m in scores_from_markets(markets, date(2026, 8, 1))}
    matches += [m for pair, m in extra.items() if pair not in have]
    return sorted(matches, key=lambda m: m.day)


def goals_model_analysis(event: MarketEvent, model: fm.GoalsModel) -> MemberAnalysis:
    home, away = event.title.split(" vs ")
    f = model.forecast(home, away)
    by_name = {home: f.home, away: f.away, "Tie": f.draw}
    if {o.name for o in event.outcomes} != set(by_name):
        raise ValueError(f"{event.event_ticker}: outcomes do not match {event.title!r}")
    return MemberAnalysis(
        persona="Goals model",
        model_id=fm.MODEL_ID,
        probabilities={o.ticker: by_name[o.name] for o in event.outcomes},
        reasoning=(
            f"Expected goals {home} {f.home_goals:.2f}, {away} {f.away_goals:.2f}, from results up to "
            f"{model.last_match}. Knows nothing about injuries, line-ups or rest."
        ),
    )
