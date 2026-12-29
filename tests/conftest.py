import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.config import Settings
from backend.schemas import Source
from backend.services.interfaces import LLMResponse
from backend.services.market_fetcher import KalshiClient

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 29, 9, tzinfo=UTC)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must not use the network")

    monkeypatch.setattr("requests.sessions.Session.send", blocked)
    monkeypatch.setattr("urllib.request.urlopen", blocked)


@pytest.fixture
def event():
    """The real Fulham vs Arsenal market, as Kalshi returned it."""
    client = KalshiClient()
    client.get = lambda path, **_: fixture("kalshi_series" if path.startswith("series") else "kalshi_event")
    return client.get_event("KXEPLGAME-26DEC30FULARS")


@pytest.fixture
def settings():
    return Settings(_env_file=None, council_models="a/one,b/two,c/three")


class FakeLLM:
    """Answers per model: a dict of outcome -> probability, or an exception to raise."""

    def __init__(self, answers: dict, sources=("https://example.com",)):
        self.answers, self.sources, self.calls = answers, [Source(url=u) for u in sources], []

    def chat(self, model, messages, *, max_tokens=8000, json_schema=None, web_search=False):
        self.calls.append({"model": model, "prompt": messages[-1]["content"], "web_search": web_search})
        content = "briefing"
        if json_schema:
            answer = self.answers[model]
            if isinstance(answer, Exception):
                raise answer
            content = answer if isinstance(answer, str) else json.dumps(
                {"probabilities": answer, "confidence": "medium", "key_factors": [], "risks": [], "reasoning": "r"}
            )
        return LLMResponse(content=content, model=model, sources=self.sources if web_search else [], cost_usd=0.1)
