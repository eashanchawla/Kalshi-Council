"""Kalshi public market data. Read-only; needs no key."""

import time
from datetime import datetime, timedelta

import requests

from backend.config import get_settings
from backend.schemas import MarketEvent, Outcome

FINAL_STATUSES = {"finalized"}
# Kalshi publishes a match's expected end, three hours after kick-off.
MATCH_LENGTH = timedelta(hours=3)


class KalshiError(RuntimeError):
    pass


def _price(market: dict, field: str) -> float:
    value = market.get(field)
    if value in (None, ""):
        raise KalshiError(f"{market.get('ticker')}: missing {field}")
    return float(value)


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)


class KalshiClient:
    def __init__(self, base_url: str | None = None, retries: int = 5, sleep=time.sleep):
        self.base_url = base_url or get_settings().kalshi_base_url
        self.retries, self.sleep = retries, sleep
        self.session = requests.Session()
        self._series: dict[str, dict] = {}

    def get(self, path: str, **params) -> dict:
        for attempt in range(self.retries + 1):
            response = self.session.get(f"{self.base_url}/{path}", params=params, timeout=30)
            if response.status_code == 200:
                return response.json()
            if attempt == self.retries or response.status_code not in (429, 500, 502, 503, 504):
                raise KalshiError(f"Kalshi HTTP {response.status_code} for {path}: {response.text[:200]}")
            self.sleep(3 * (attempt + 1))
        raise AssertionError("unreachable")

    def get_all(self, path: str, key: str, **params) -> list[dict]:
        items, cursor = [], ""
        while True:
            page = self.get(path, **params, **({"cursor": cursor} if cursor else {}))
            items += page.get(key) or []
            cursor = page.get("cursor")
            if not cursor:
                return items

    def list_events(self, series_ticker: str) -> list[MarketEvent]:
        raw = self.get_all(
            "events", "events", series_ticker=series_ticker, status="open", with_nested_markets="true", limit=100
        )
        return [self._event(e) for e in raw if any(m["status"] == "active" for m in e.get("markets") or [])]

    def get_event(self, event_ticker: str) -> MarketEvent:
        return self._event(self.get(f"events/{event_ticker}", with_nested_markets="true")["event"])

    def get_settlement(self, ticker: str) -> tuple[float, datetime] | None:
        market = self.get(f"markets/{ticker}")["market"]
        if market["status"] not in FINAL_STATUSES:
            return None
        return _price(market, "settlement_value_dollars"), _time(market["settlement_ts"])

    def _event(self, raw: dict) -> MarketEvent:
        series = raw["series_ticker"]
        if series not in self._series:
            self._series[series] = self.get(f"series/{series}")["series"]
        markets = [m for m in raw["markets"] if m["status"] == "active"]
        if not markets:
            raise KalshiError(f"{raw['event_ticker']}: no active markets")
        first = markets[0]
        ends = first.get("expected_expiration_time")
        is_match = raw["category"] == "Sports" and ends
        return MarketEvent(
            event_ticker=raw["event_ticker"],
            series_ticker=series,
            title=raw["title"],
            category=raw["category"],
            rules="\n".join(f"{m['yes_sub_title']}: {m['rules_primary']}" for m in markets),
            starts_at=_time(ends) - MATCH_LENGTH if is_match else None,
            close_time=_time(first["close_time"]),
            fee_multiplier=float(self._series[series]["fee_multiplier"]),
            mutually_exclusive=bool(raw.get("mutually_exclusive")),
            outcomes=[
                Outcome(
                    ticker=m["ticker"],
                    name=m["yes_sub_title"],
                    yes_bid=_price(m, "yes_bid_dollars"),
                    yes_ask=_price(m, "yes_ask_dollars"),
                    no_ask=_price(m, "no_ask_dollars"),
                    volume=float(m["volume_fp"]),
                    open_interest=float(m["open_interest_fp"]),
                )
                for m in markets
            ],
        )
