# Kalshi Council

Several AI models, called through OpenRouter, forecast Kalshi prediction markets. The app stores every
forecast, simulates bets, and checks the results. **It never places real bets.**

## How a prediction works

1. Read the event and its prices from Kalshi's public API.
2. Research it with web search. If the search returns no sources, the run fails.
3. Three AI models each estimate the chances. They are not shown Kalshi's price. For Premier League
   matches, a statistical goals model is a fourth member.
4. Average the estimates, compare them with the price after fees, and record a simulated bet or a pass.
5. After the event settles, record the outcome and the simulated profit or loss.

## Does it beat the market?

Not proven. On 553 past matches the goals model had no reliable edge over Kalshi's prices, and no betting
rule showed a profit that could be told apart from luck. See `data/backtest_market.txt`. The AI council
cannot be tested on past events because the models may already know the results.

## Setup

Needs Python 3.13 and an [OpenRouter](https://openrouter.ai) key.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # then add your OpenRouter key
```

## Use

```bash
python -m backend.cli epl --date 2026-12-30     # forecast that day's Premier League matches (about $0.40 each)
python -m backend.cli import predictions/epl-2026-12-30.json
python -m backend.cli results                   # record outcomes of settled matches
uvicorn backend.main:app --reload               # API; docs at http://localhost:8000/docs
```

The API's market, prediction and analytics endpoints are stubs that return 501 until they are built.

## Tests

```bash
pytest && ruff check .                          # no keys or network needed
python -m scripts.backtest_goals_model          # goals model against base rates
python -m scripts.backtest_market               # goals model against Kalshi's prices
```

## Layout

| Path | Contents |
|---|---|
| `backend/schemas.py` | Data types shared by every part |
| `backend/services/` | Kalshi and OpenRouter clients, research, council, betting, goals model |
| `backend/routers/` | API endpoints |
| `backend/workers/` | Result checker |
| `frontend/src/api/types.ts` | Generated TypeScript types |
| `data/`, `predictions/`, `reports/` | Backtest data, saved forecasts, report pages |
| `docs/plan.md` | What is built and what comes next |
| `kalshi_council/` | The old version, to be deleted |

This is a research project, not financial advice.
