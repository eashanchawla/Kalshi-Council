"""Boundaries between features. Code against these, and fake them in tests."""

from typing import Any, Protocol

from pydantic import BaseModel

from backend.schemas import MarketEvent, Order, Source


class LLMResponse(BaseModel):
    content: str
    model: str
    sources: list[Source] = []
    web_searches: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0


class LLMClient(Protocol):
    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 8000,
        json_schema: dict[str, Any] | None = None,
        web_search: bool = False,
    ) -> LLMResponse: ...


class MarketSource(Protocol):
    def list_events(self, series_ticker: str) -> list[MarketEvent]: ...

    def get_event(self, event_ticker: str) -> MarketEvent: ...

    def get_settlement(self, ticker: str) -> tuple[float, Any] | None:
        """(settlement value, time) once final, otherwise None."""


class Broker(Protocol):
    name: str

    def place(self, order: Order) -> Order: ...
