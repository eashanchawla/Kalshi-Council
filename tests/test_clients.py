from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from backend.services.market_fetcher import KalshiClient, KalshiError
from backend.services.openrouter import LLMError, OpenRouterClient
from tests.conftest import fixture


def reply(status=200, body=None):
    return MagicMock(status_code=status, json=lambda: body, text=str(body))


def test_event_is_parsed_from_real_payload(event):
    assert event.title == "Fulham vs Arsenal"
    assert event.starts_at == datetime(2026, 12, 30, 19, 30, tzinfo=UTC)
    assert event.mutually_exclusive
    prices = {o.name: (o.yes_bid, o.yes_ask, o.no_ask) for o in event.outcomes}
    assert prices["Arsenal"] == (0.65, 0.66, 0.35)
    assert set(prices) == {"Fulham", "Arsenal", "Tie"}


def test_missing_price_is_an_error_not_zero():
    raw = fixture("kalshi_event")
    del raw["event"]["markets"][0]["yes_ask_dollars"]
    client = KalshiClient()
    client.get = lambda path, **_: fixture("kalshi_series") if path.startswith("series") else raw
    with pytest.raises(KalshiError, match="yes_ask_dollars"):
        client.get_event("X")


def test_kalshi_retries_rate_limits_and_follows_pages():
    client = KalshiClient(sleep=lambda _: None)
    client.session.get = MagicMock(side_effect=[
        reply(429), reply(body={"markets": [1], "cursor": "next"}), reply(body={"markets": [2], "cursor": ""}),
    ])
    assert client.get_all("markets", "markets") == [1, 2]
    assert client.session.get.call_args.kwargs["params"]["cursor"] == "next"


@pytest.mark.parametrize("status,expected", [("active", None), ("determined", None), ("finalized", 1.0)])
def test_only_final_markets_count_as_settled(status, expected):
    client = KalshiClient()
    client.get = lambda path: {"market": {
        "status": status, "settlement_value_dollars": "1.0000", "settlement_ts": "2026-12-30T21:30:00Z"}}
    settled = client.get_settlement("X")
    assert (settled and settled[0]) == expected


def test_openrouter_reads_citations_and_cost(monkeypatch):
    post = MagicMock(return_value=reply(body=fixture("openrouter_search")))
    monkeypatch.setattr("backend.services.openrouter.requests.post", post)
    r = OpenRouterClient("key").chat("m", [{"role": "user", "content": "q"}], web_search=True, json_schema={})
    assert r.sources[0].url.startswith("https://www.sofascore.com/")
    assert r.web_searches == 1
    assert r.cost_usd == pytest.approx(0.100908)
    assert post.call_args.kwargs["json"]["tools"][0]["type"] == "openrouter:web_search"
    assert post.call_args.kwargs["timeout"]


@pytest.mark.parametrize("body,message", [
    ({"error": {"message": "no credit"}}, "no credit"),
    ({"choices": []}, "no choices"),
    ({"choices": [{"message": {"content": None}, "finish_reason": "stop"}]}, "empty"),
    ({"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]}, "cut off"),
])
def test_openrouter_bad_answers_raise(monkeypatch, body, message):
    monkeypatch.setattr("backend.services.openrouter.requests.post", lambda *a, **k: reply(body=body))
    with pytest.raises(LLMError, match=message):
        OpenRouterClient("key").chat("m", [])


def test_openrouter_retries_then_gives_up(monkeypatch):
    post = MagicMock(return_value=reply(503))
    monkeypatch.setattr("backend.services.openrouter.requests.post", post)
    with pytest.raises(LLMError, match="503"):
        OpenRouterClient("key", retries=2, sleep=lambda _: None).chat("m", [])
    assert post.call_count == 3


def test_no_key_needed_until_a_call_is_made(monkeypatch):
    monkeypatch.setattr("backend.services.openrouter.get_settings", lambda: MagicMock(openrouter_api_key=None))
    client = OpenRouterClient()
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        client.chat("m", [])
