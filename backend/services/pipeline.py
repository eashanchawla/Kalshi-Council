"""Run one event end to end: research, council, consensus, decision, simulated order."""

from collections.abc import Callable
from datetime import datetime

from backend.config import Settings
from backend.schemas import MarketEvent, MemberAnalysis, PredictionRecord
from backend.services import betting, consensus, council, researcher
from backend.services.interfaces import Broker, LLMClient


def predict(
    event: MarketEvent,
    *,
    llm: LLMClient,
    broker: Broker,
    settings: Settings,
    now: datetime,
    rotation: int = 0,
    extra_member: Callable[[MarketEvent], MemberAnalysis] | None = None,
) -> PredictionRecord:
    """Never raises for a failed step: the failure is recorded on the prediction."""
    record = PredictionRecord(status="running", created_at=now, event=event)
    try:
        if event.starts_at and event.starts_at <= now:
            raise RuntimeError("Event has already started")
        if extra_member:  # free and fast, so fail here before paying for research
            record.analyses.append(extra_member(event))
        record.research = researcher.research(event, llm, settings.research_model, now)
        record.cost_usd += record.research.cost_usd
        members = council.run_council(event, record.research, settings.council_model_list, rotation, llm, now)
        record.cost_usd += sum(m.cost_usd for m in members)
        record.analyses = members + record.analyses
        record.consensus = consensus.combine(event, record.analyses)
        record.decisions, orders = betting.decide(
            event, record.consensus, stake=settings.stake_usd, min_edge=settings.min_edge,
            min_confidence=settings.min_confidence,
        )
        record.orders = [broker.place(o) for o in orders]
        record.status = "complete"
    except Exception as exc:  # noqa: BLE001 - one bad event must not stop the others
        record.status, record.error = "failed", f"{type(exc).__name__}: {exc}"[:500]
        return record
    try:
        record.consensus.summary, cost = consensus.explain(event, record.analyses, llm, settings.summary_model)
        record.cost_usd += cost
    except RuntimeError as exc:
        record.consensus.summary = f"(No summary: {exc})"[:300]
    return record
