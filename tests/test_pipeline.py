import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from backend.database import init_db, make_engine
from backend.models import Prediction
from backend.schemas import MemberAnalysis
from backend.services import council, store
from backend.services.brokers.dry_run import DryRunBroker
from backend.services.pipeline import predict
from backend.workers.result_checker import check_results
from tests.conftest import NOW, FakeLLM

FAVOURS_FULHAM = {"fulham": 0.35, "arsenal": 0.40, "tie": 0.25}


def run(event, settings, answers=None, now=NOW, **kwargs):
    llm = FakeLLM(answers or dict.fromkeys(("a/one", "b/two", "c/three"), FAVOURS_FULHAM), **kwargs)
    return predict(event, llm=llm, broker=DryRunBroker(), settings=settings, now=now), llm


def test_full_run(event, settings):
    r, llm = run(event, settings)
    assert r.status == "complete", r.error
    assert {a.model_id for a in r.analyses} == {"a/one", "b/two", "c/three"}
    assert sum(r.consensus.probabilities.values()) == pytest.approx(1)
    assert [o.broker for o in r.orders] == ["dry_run"]
    assert r.cost_usd == pytest.approx(0.5)  # research, three members, summary
    assert r.consensus.summary


def test_market_prices_never_reach_the_models(event, settings):
    _, llm = run(event, settings)
    for call in llm.calls[:4]:
        assert not re.search(r"0\.\d\d|\d\d?\s?(%|¢|cents)", call["prompt"]), call["prompt"]


def test_one_failed_member_is_excluded_not_guessed(event, settings):
    r, _ = run(event, settings, {"a/one": RuntimeError("down"), "b/two": FAVOURS_FULHAM, "c/three": FAVOURS_FULHAM})
    assert r.status == "complete"
    failed = [a for a in r.analyses if a.status == "failed"]
    assert len(failed) == 1 and failed[0].probabilities == {} and "down" in failed[0].error
    assert max(r.consensus.probabilities.values()) == pytest.approx(0.40)


@pytest.mark.parametrize("bad", ["not json", {"fulham": 0.9, "arsenal": 0.9, "tie": 0.9}, {"fulham": 1}])
def test_two_bad_members_fail_the_run(event, settings, bad):
    r, _ = run(event, settings, {"a/one": bad, "b/two": bad, "c/three": FAVOURS_FULHAM})
    assert r.status == "failed" and not r.orders


def test_no_sources_fails_the_run(event, settings):
    r, llm = run(event, settings, sources=())
    assert r.status == "failed" and "no sources" in r.error
    assert len(llm.calls) == 1


def test_started_event_is_refused_before_spending(event, settings):
    r, llm = run(event, settings, now=event.starts_at + timedelta(minutes=1))
    assert r.status == "failed" and not llm.calls


def test_personas_rotate_across_models():
    models = ["a", "b", "c"]
    pairs = {pair for i in range(3) for pair in council.assign(models, i)}
    assert len(pairs) == 9


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    init_db(engine)
    with Session(engine) as s:
        yield s


def test_record_survives_the_database_and_results_are_idempotent(event, settings, session):
    r, _ = run(event, settings)
    r.id = store.save(session, r)
    session.expire_all()
    assert store.load(session.get(Prediction, r.id)) == r

    class Source:
        def get_settlement(self, ticker):
            if ticker.endswith("TIE"):
                raise RuntimeError("Kalshi is down")
            return (1.0 if ticker.endswith("FUL") else 0.0), NOW

    assert check_results(session, Source()) == 2  # the failing market does not stop the others
    assert check_results(session, Source()) == 0
    loaded = store.load(session.get(Prediction, r.id))
    assert len(loaded.results) == 2
    assert sum(x.pnl for x in loaded.results) == pytest.approx(r.orders[0].contracts - r.orders[0].cost)


def test_failed_run_can_be_stored(event, settings, session):
    r, _ = run(event, settings, sources=())
    r.id = store.save(session, r)
    assert store.load(session.get(Prediction, r.id)) == r


def test_migration_matches_models(tmp_path):
    from_models = make_engine(f"sqlite:///{tmp_path}/new/dir/a.db")
    init_db(from_models)
    from_sql = make_engine(f"sqlite:///{tmp_path}/b.db")
    raw = from_sql.raw_connection()
    raw.executescript((Path(__file__).parent.parent / "migrations/001_initial.sql").read_text())

    def describe(engine):
        i = inspect(engine)
        return {
            t: (
                [(c["name"], str(c["type"]), c["nullable"]) for c in i.get_columns(t)],
                sorted((x["name"], tuple(x["column_names"]), x["unique"]) for x in i.get_indexes(t)),
                [(f["constrained_columns"], f["referred_table"]) for f in i.get_foreign_keys(t)],
                [u["column_names"] for u in i.get_unique_constraints(t)],
            )
            for t in i.get_table_names()
        }

    assert describe(from_models) == describe(from_sql)


def test_goals_model_joins_the_council(event, settings):
    from backend.services import epl
    from backend.services.football_model import GoalsModel, Match

    teams = ["Fulham", "Arsenal", "Chelsea", "Everton"]
    matches = [
        Match(date(2026, 9, 1) + timedelta(days=7 * k + i), h, a, 3 if h == "Arsenal" else 1,
              3 if a == "Arsenal" else 1, 1, "2026-27")
        for k in range(4) for i, (h, a) in enumerate((x, y) for x in teams for y in teams if x != y)
    ]
    model = GoalsModel().fit(matches, date(2026, 12, 30))
    member = epl.goals_model_analysis(event, model)
    assert isinstance(member, MemberAnalysis)
    by_code = {t[-3:]: p for t, p in member.probabilities.items()}
    assert sum(by_code.values()) == pytest.approx(1)
    assert by_code["ARS"] > 0.5 > by_code["FUL"]


def test_goals_model_never_sees_the_future():
    from backend.services.football_model import GoalsModel, Match

    day = date(2026, 10, 1)
    past = [
        Match(day - timedelta(days=9), "A", "B", 1, 0, 1, "s"),
        Match(day - timedelta(days=5), "B", "A", 2, 1, 1, "s"),
    ]
    future = [Match(day, "A", "B", 9, 0, 1, "s")]
    assert GoalsModel().fit(past, day).forecast("A", "B") == GoalsModel().fit(past + future, day).forecast("A", "B")


def test_goal_markets_come_from_the_same_scores():
    from backend.services.football_model import GoalsModel, Match

    day = date(2026, 10, 1)
    past = [Match(day - timedelta(days=d), h, a, 2, 1, 1, "s") for d, h, a in ((9, "A", "B"), (5, "B", "A"))]
    f = GoalsModel().fit(past, day).forecast("A", "B")
    assert f.over(0.5) == pytest.approx(1 - f.scores[0, 0])
    assert f.over(1.5) > f.over(2.5) > f.over(3.5)
    assert f.both_score == pytest.approx(1 - f.scores[0].sum() - f.scores[:, 0].sum() + f.scores[0, 0])
