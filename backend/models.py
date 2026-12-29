"""Database tables. migrations/001_initial.sql must match (tests check it)."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base, UTCDateTime


def _now() -> datetime:
    return datetime.now(UTC)


class Prediction(Base):
    """One council run on one event."""

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_ticker: Mapped[str] = mapped_column(String, index=True)
    series_ticker: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    category: Mapped[str] = mapped_column(String, index=True)
    rules: Mapped[str] = mapped_column(Text, default="")
    starts_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    close_time: Mapped[datetime] = mapped_column(UTCDateTime)
    fee_multiplier: Mapped[float] = mapped_column(Float, default=1)
    mutually_exclusive: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String, index=True)
    error: Mapped[str | None] = mapped_column(Text)
    research_summary: Mapped[str | None] = mapped_column(Text)
    research_model: Mapped[str | None] = mapped_column(String)
    research_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float | None] = mapped_column(Float)
    spread: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text, default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)

    outcomes: Mapped[list["PredictionOutcome"]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan", order_by="PredictionOutcome.id"
    )
    analyses: Mapped[list["CouncilAnalysis"]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan", order_by="CouncilAnalysis.id"
    )


class PredictionOutcome(Base):
    """One tradable outcome: the market snapshot, the council's number and the decision."""

    __tablename__ = "prediction_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id"), index=True)
    market_ticker: Mapped[str] = mapped_column(String, index=True)
    name: Mapped[str] = mapped_column(String)
    yes_bid: Mapped[float] = mapped_column(Float)
    yes_ask: Mapped[float] = mapped_column(Float)
    no_ask: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float)
    open_interest: Mapped[float] = mapped_column(Float)
    probability: Mapped[float | None] = mapped_column(Float)
    recommendation: Mapped[str | None] = mapped_column(String)
    edge: Mapped[float | None] = mapped_column(Float)
    expected_value: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str | None] = mapped_column(Text)

    prediction: Mapped[Prediction] = relationship(back_populates="outcomes")
    order: Mapped["OrderRow | None"] = relationship(back_populates="outcome", cascade="all, delete-orphan")
    result: Mapped["Result | None"] = relationship(back_populates="outcome", cascade="all, delete-orphan")


class CouncilAnalysis(Base):
    __tablename__ = "council_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id"), index=True)
    persona: Mapped[str] = mapped_column(String)
    model_id: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String)
    probabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[str | None] = mapped_column(String)
    key_factors: Mapped[list] = mapped_column(JSON, default=list)
    risks: Mapped[list] = mapped_column(JSON, default=list)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)

    prediction: Mapped[Prediction] = relationship(back_populates="analyses")


class OrderRow(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outcome_id: Mapped[int] = mapped_column(ForeignKey("prediction_outcomes.id"), unique=True)
    side: Mapped[str] = mapped_column(String)
    contracts: Mapped[int] = mapped_column(Integer)
    price: Mapped[float] = mapped_column(Float)
    fee: Mapped[float] = mapped_column(Float)
    cost: Mapped[float] = mapped_column(Float)
    broker: Mapped[str] = mapped_column(String)

    outcome: Mapped[PredictionOutcome] = relationship(back_populates="order")


class Result(Base):
    __tablename__ = "results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outcome_id: Mapped[int] = mapped_column(ForeignKey("prediction_outcomes.id"), unique=True)
    settlement_value: Mapped[float] = mapped_column(Float)
    pnl: Mapped[float] = mapped_column(Float)
    resolved_at: Mapped[datetime] = mapped_column(UTCDateTime)

    outcome: Mapped[PredictionOutcome] = relationship(back_populates="result")
