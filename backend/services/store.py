"""Convert between `PredictionRecord` and database rows."""

from sqlalchemy.orm import Session

from backend.models import CouncilAnalysis, OrderRow, Prediction, PredictionOutcome, Result
from backend.schemas import (
    Consensus,
    Decision,
    MarketEvent,
    MemberAnalysis,
    Order,
    Outcome,
    OutcomeResult,
    PredictionRecord,
    Research,
)

_EVENT = ("event_ticker", "series_ticker", "title", "category", "rules", "starts_at", "close_time",
          "fee_multiplier", "mutually_exclusive")
_OUTCOME = ("name", "yes_bid", "yes_ask", "no_ask", "volume", "open_interest")
_ANALYSIS = tuple(MemberAnalysis.model_fields)
_ORDER = ("side", "contracts", "price", "fee", "cost", "broker")
_DECISION = ("recommendation", "edge", "expected_value", "reason")
_RESULT = ("settlement_value", "pnl", "resolved_at")


def _pick(obj, fields) -> dict:
    return {f: getattr(obj, f) for f in fields}


def save(session: Session, r: PredictionRecord) -> int:
    """Insert, or replace the contents of an existing prediction when `r.id` is set."""
    row = session.get(Prediction, r.id) if r.id else None
    if row is None:
        row = Prediction(id=r.id)
        session.add(row)
    else:
        row.outcomes.clear()
        row.analyses.clear()
        session.flush()
    for field, value in _pick(r.event, _EVENT).items():
        setattr(row, field, value)
    row.status, row.error, row.created_at, row.cost_usd = r.status, r.error, r.created_at, r.cost_usd
    if r.research:
        row.research_summary, row.research_model = r.research.summary, r.research.model_id
        row.research_cost_usd = r.research.cost_usd
        row.sources = [s.model_dump() for s in r.research.sources]
    if r.consensus:
        row.confidence, row.spread, row.summary = r.consensus.confidence, r.consensus.spread, r.consensus.summary
    row.analyses = [CouncilAnalysis(**_pick(a, _ANALYSIS)) for a in r.analyses]
    decisions = {d.ticker: d for d in r.decisions}
    orders = {o.ticker: o for o in r.orders}
    results = {x.ticker: x for x in r.results}
    for o in r.event.outcomes:
        out = PredictionOutcome(market_ticker=o.ticker, **_pick(o, _OUTCOME))
        if r.consensus:
            out.probability = r.consensus.probabilities[o.ticker]
        if d := decisions.get(o.ticker):
            for field, value in _pick(d, _DECISION).items():
                setattr(out, field, value)
        if order := orders.get(o.ticker):
            out.order = OrderRow(**_pick(order, _ORDER))
        if result := results.get(o.ticker):
            out.result = Result(**_pick(result, _RESULT))
        row.outcomes.append(out)
    session.commit()
    return row.id


def load(row: Prediction) -> PredictionRecord:
    outs = row.outcomes
    has_consensus = row.confidence is not None
    return PredictionRecord(
        id=row.id, status=row.status, error=row.error, created_at=row.created_at, cost_usd=row.cost_usd,
        event=MarketEvent(
            **_pick(row, _EVENT), outcomes=[Outcome(ticker=o.market_ticker, **_pick(o, _OUTCOME)) for o in outs]
        ),
        research=Research(
            summary=row.research_summary, sources=row.sources, model_id=row.research_model,
            cost_usd=row.research_cost_usd,
        ) if row.research_summary else None,
        analyses=[MemberAnalysis(**_pick(a, _ANALYSIS)) for a in row.analyses],
        consensus=Consensus(
            probabilities={o.market_ticker: o.probability for o in outs},
            confidence=row.confidence, spread=row.spread, summary=row.summary,
        ) if has_consensus else None,
        decisions=[Decision(ticker=o.market_ticker, **_pick(o, _DECISION)) for o in outs if o.recommendation],
        orders=[Order(ticker=o.market_ticker, **_pick(o.order, _ORDER)) for o in outs if o.order],
        results=[OutcomeResult(ticker=o.market_ticker, **_pick(o.result, _RESULT)) for o in outs if o.result],
    )
