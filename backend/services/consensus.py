"""Combine member estimates in code. The LLM only writes the explanation."""

from backend.schemas import Consensus, MarketEvent, MemberAnalysis
from backend.services.interfaces import LLMClient

MIN_LLM_MEMBERS = 2
# Confidence reaches 0 when members differ by this much on any outcome.
FULL_DISAGREEMENT = 0.30


class ConsensusError(RuntimeError):
    pass


def combine(event: MarketEvent, analyses: list[MemberAnalysis]) -> Consensus:
    valid = [a for a in analyses if a.status == "ok"]
    if sum(not a.model_id.startswith("stats/") for a in valid) < MIN_LLM_MEMBERS:
        raise ConsensusError("Fewer than two council models gave a usable answer")
    mean, spread = {}, 0.0
    for outcome in event.outcomes:
        values = [a.probabilities[outcome.ticker] for a in valid]
        mean[outcome.ticker] = sum(values) / len(values)
        spread = max(spread, max(values) - min(values))
    return Consensus(probabilities=mean, spread=spread, confidence=max(0.0, 1 - spread / FULL_DISAGREEMENT))


def explain(event: MarketEvent, analyses: list[MemberAnalysis], llm: LLMClient, model: str) -> tuple[str, float]:
    names = {o.ticker: o.name for o in event.outcomes}
    views = "\n\n".join(
        f"{a.persona}: " + ", ".join(f"{names[t]} {p:.0%}" for t, p in a.probabilities.items()) + f"\n{a.reasoning}"
        for a in analyses
        if a.status == "ok"
    )
    prompt = (
        f"Forecasts for: {event.title}\n\n{views}\n\n"
        "In at most 80 words of plain prose, say where these forecasters agree and what drives the largest "
        "disagreement. Do not add your own forecast."
    )
    reply = llm.chat(model, [{"role": "user", "content": prompt}])
    return reply.content.strip(), reply.cost_usd
