"""Evidence gathering with live web search. No search, no research: it never falls back to memory."""

from datetime import datetime

from backend.schemas import MarketEvent, Research
from backend.services.interfaces import LLMClient

SPORT_TOPICS = (
    "recent form, injuries and suspensions, expected line-ups, days of rest and fixture congestion, "
    "manager comments, and recent meetings"
)
GENERAL_TOPICS = "the current state of affairs, scheduled events before the deadline, base rates, and expert views"


class ResearchError(RuntimeError):
    pass


def research(event: MarketEvent, llm: LLMClient, model: str, now: datetime) -> Research:
    topics = SPORT_TOPICS if event.category == "Sports" else GENERAL_TOPICS
    starts = f"\nStarts: {event.starts_at:%Y-%m-%d %H:%M} UTC" if event.starts_at else ""
    prompt = f"""Research this question for a forecasting panel. It is now {now:%Y-%m-%d %H:%M} UTC.

Question: {event.title}{starts}
How it resolves:
{event.rules}

Search the web for {topics}.

Write a factual briefing of at most 500 words:
- Give dates for facts, and prefer the most recent reports.
- Separate confirmed facts from rumour, and say what you could not find.
- Do not report betting odds, prediction-market prices or tipsters' picks, and do not give a forecast.
  The panel must form its own view."""
    reply = llm.chat(model, [{"role": "user", "content": prompt}], web_search=True)
    if not reply.sources:
        raise ResearchError("Web search returned no sources")
    return Research(summary=reply.content, sources=reply.sources, model_id=model, cost_usd=reply.cost_usd)
