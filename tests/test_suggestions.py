import json

import pytest

from app import agent, suggestions
from app.compiler import run
from app.db import ro_engine
from app.schema import QuerySpec
from conftest import canned

ALL = {"mode": "preset", "preset": "all_time"}
THIS_YEAR = {"mode": "preset", "preset": "this_year"}


def spec(**kw):
    kw.setdefault("person", None); kw.setdefault("metrics", []); kw.setdefault("period", ALL)
    return QuerySpec.model_validate(kw)


SHAPES = {
    "person total": spec(person={"reference": "P001"}, metrics=["paid_count"], period=THIS_YEAR),
    "person all time": spec(person={"reference": "P001"}, metrics=["paid_aed"]),
    "everyone total": spec(metrics=["paid_aed"], period=THIS_YEAR),
    "ranking": spec(metrics=["paid_aed"], group_by="person", include_top_ties=True, period=THIS_YEAR),
    "by category": spec(metrics=["paid_aed"], group_by="category", period=THIS_YEAR),
    "by month": spec(person={"reference": "P001"}, metrics=["paid_aed"], group_by="month", period=THIS_YEAR),
    "list": spec(mode="list", person={"reference": "P001"}),
    "gaps": spec(mode="gaps", person={"reference": "P001"}, period=THIS_YEAR),
    "compare": spec(person={"reference": "P001"}, metrics=["paid_aed"], compare_to="same_period_last_year", period=THIS_YEAR),
    "gap metric": spec(person={"reference": "P001"}, metrics=["avg_gap_days"], period=THIS_YEAR),
    "pending snapshot": spec(metrics=["pending_count"]),
}


@pytest.fixture
def eng(built):
    return ro_engine(built / "assistance.db")


@pytest.mark.parametrize("name", list(SHAPES))
def test_every_chip_is_answerable_by_the_engine(name, eng):
    sp = SHAPES[name]
    keys = suggestions.applicable(sp)
    assert len(keys) <= 3
    for k in keys:
        v = suggestions.variant(sp, k)                     # valid QuerySpec
        pid = None
        if v.person is not None:
            from app import people
            pid = people.find_people(v.person, eng)[0]["person_id"]
        r = run(v, pid, engine=eng)                        # and it compiles and runs
        assert r.columns


def test_expected_chips_per_shape():
    labels = lambda n: [c["label"] for c in suggestions.build(SHAPES[n])]
    assert labels("person total") == ["Break it down by category", "Compare with last year", "Show the requests"]
    assert labels("ranking") == ["Show the top 5", "Same for last month", "Show as percentages"]
    assert "Show as percentages" in labels("by category")
    assert labels("list") == ["Total paid for these"] and labels("gaps") == ["Average gap between grants"]
    assert "Compare with last year" not in labels("person all time")
    assert labels("everyone total")[1] == "Who received the most?"
    assert suggestions.build(spec(mode="unsupported", reason="x")) == []
    for chips in (suggestions.build(s) for s in SHAPES.values()):
        assert all(set(c) == {"label", "question"} for c in chips)


def test_agent_answers_carry_suggestions(db):
    agent.SESSIONS.clear()
    r = agent.ask("s", "q", "instant", "m", complete=canned(json.dumps(
        {"person": {"reference": "P001"}, "metrics": ["paid_count"], "period": THIS_YEAR})))
    assert [c["label"] for c in r.suggestions] == ["Break it down by category", "Compare with last year", "Show the requests"]
    r = agent.ask("s", "q", "instant", "m", complete=canned(json.dumps(
        {"mode": "unsupported", "reason": "x", "person": None, "metrics": [], "period": ALL})))
    assert r.suggestions == []
