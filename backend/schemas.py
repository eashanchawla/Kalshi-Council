"""Shared contract. Probabilities and prices are 0-1 numbers; times are UTC.

A `MarketEvent` is one question with one or more outcomes. A yes/no market has
one outcome; a football match has three (home, away, tie) that exclude each other.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Probability = Annotated[float, Field(ge=0, le=1)]
Side = Literal["YES", "NO"]
Recommendation = Literal["BUY_YES", "BUY_NO", "PASS"]


class Outcome(BaseModel):
    ticker: str
    name: str
    yes_bid: Probability
    yes_ask: Probability
    no_ask: Probability
    volume: float = 0
    open_interest: float = 0


class MarketEvent(BaseModel):
    event_ticker: str
    series_ticker: str
    title: str
    category: str
    rules: str = ""
    starts_at: datetime | None = None
    close_time: datetime
    fee_multiplier: float = 1
    mutually_exclusive: bool = False
    outcomes: list[Outcome] = Field(min_length=1)


class Source(BaseModel):
    url: str
    title: str = ""


class Research(BaseModel):
    summary: str
    sources: list[Source] = Field(min_length=1)
    model_id: str
    cost_usd: float = 0


class MemberAnalysis(BaseModel):
    persona: str
    model_id: str
    status: Literal["ok", "failed"] = "ok"
    # Keyed by outcome ticker. Empty when status is "failed".
    probabilities: dict[str, Probability] = {}
    confidence: Literal["low", "medium", "high"] | None = None
    key_factors: list[str] = []
    risks: list[str] = []
    reasoning: str = ""
    error: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0


class Consensus(BaseModel):
    probabilities: dict[str, Probability]
    # 1 = full agreement between members; falls as their estimates spread.
    confidence: Probability
    spread: Probability
    summary: str = ""


class Decision(BaseModel):
    ticker: str
    recommendation: Recommendation
    edge: float  # expected profit per contract after fees, best side
    expected_value: float  # dollars, for the whole order
    reason: str


class Order(BaseModel):
    ticker: str
    side: Side
    contracts: int = Field(gt=0)
    price: Probability
    fee: float
    cost: float  # contracts * price + fee
    broker: str = "dry_run"


class PredictionRecord(BaseModel):
    """Everything about one prediction: what the pipeline makes and the API returns."""

    id: int | None = None
    status: Literal["pending", "running", "complete", "failed"]
    error: str | None = None
    created_at: datetime
    event: MarketEvent
    research: Research | None = None
    analyses: list[MemberAnalysis] = []
    consensus: Consensus | None = None
    decisions: list[Decision] = []
    orders: list[Order] = []
    results: list["OutcomeResult"] = []
    cost_usd: float = 0


class OutcomeResult(BaseModel):
    ticker: str
    settlement_value: Probability  # 1 = YES, 0 = NO, between = settled at a fair price
    pnl: float
    resolved_at: datetime


class PredictionPage(BaseModel):
    items: list[PredictionRecord]
    total: int
    limit: int
    offset: int


class RunRequest(BaseModel):
    event_ticker: str | None = None
    category: str | None = None


class RunAccepted(BaseModel):
    id: int
    status: Literal["pending"] = "pending"


class AnalyticsSummary(BaseModel):
    predictions: int
    resolved: int
    bets: int
    win_rate: float | None
    pnl: float
    cost_usd: float
    council_brier: float | None
    market_brier: float | None


class ModelAccuracy(BaseModel):
    model_id: str
    persona: str | None
    samples: int
    failure_rate: float
    brier: float | None
    directional_accuracy: float | None
    cost_usd: float


class CalibrationBucket(BaseModel):
    lower: Probability
    upper: Probability
    samples: int
    mean_predicted: float | None
    observed_rate: float | None


class TimelinePoint(BaseModel):
    day: str
    pnl: float
    cumulative_pnl: float
    resolved: int


PredictionRecord.model_rebuild()
