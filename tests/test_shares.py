"""Shares are divided by the total without the measured filter; lifetime and combined-people questions."""
import json

import pytest

from app import agent, compiler, db as appdb, people
from app.schema import QuerySpec

ALL = {"mode": "preset", "preset": "all_time"}
YEAR = {"mode": "preset", "preset": "this_year"}
CASH = {"category": "cash"}


@pytest.fixture(autouse=True)
def on_build(built, monkeypatch):
    monkeypatch.setattr(appdb, "DB_PATH", built / "assistance.db")
    monkeypatch.setattr(appdb, "postgres_url", lambda: None)
    people._directory.clear(), people._indexes.clear()
    agent.SESSIONS.clear()


def one(sql, *args):
    with appdb.ro_engine().connect() as c:
        return c.exec_driver_sql(sql, args).scalar()


PAID_2026 = "SELECT SUM(paid_amount) FROM v_exec_assistance WHERE is_paid=1 AND paid_date >= '2026-01-01' AND paid_date < '2026-12-08'"


def ask(question, **spec):
    content = json.dumps({"person": None, "metrics": ["paid_aed"], "period": YEAR, **spec}, ensure_ascii=False)
    return agent.ask("s", question, 0, "fake", complete=lambda *a, **k: {"content": content, "model": "fake", "ms": 0})


def cash_pct():
    return round(100 * one(PAID_2026 + " AND category='cash'") / one(PAID_2026), 2)


SHARE_QUESTIONS = [
    "How much of this year's assistance was direct cash, as a percentage?",
    "What share of this year's money went out as cash?",
    "Cash is what percent of what we paid this year?",
    "What proportion of 2026 payments were cash grants?",
    "كم نسبة المساعدات النقدية من إجمالي هذا العام؟",
    "ما هي النسبة المئوية للمساعدات النقدية هذا العام؟",
]


@pytest.mark.parametrize("question", SHARE_QUESTIONS)
@pytest.mark.parametrize("shape", [
    dict(filters=CASH, share_of=["category"]),
    dict(filters=CASH, group_by="category", show_share=True),       # what the live model sent for Q060
    dict(filters=CASH, show_share=True),
    dict(filters=CASH, group_by="category", share_of=["category"]),
])
def test_a_share_is_divided_by_the_total_without_its_filter(question, shape):
    r = ask(question, **shape)
    assert r.status == "answer", r.answer
    assert r.steps["rows"][0][-1] == cash_pct() and cash_pct() < 100
    assert f"{cash_pct():g}%" in r.answer


def test_the_answer_shows_both_amounts():
    r = ask("What percent was cash this year?", filters=CASH, share_of=["category"])
    assert f"AED {one(PAID_2026 + ' AND category=?', 'cash'):,} of AED {one(PAID_2026):,} paid" in r.answer
    assert r.block["payload"]["unit"] == "%" and r.evidence["total_records"] > 0


def test_scope_filters_stay_in_the_denominator():
    medical = "SELECT SUM(paid_amount) FROM v_exec_assistance WHERE is_paid=1 AND category='medical'"
    want = round(100 * one(medical + " AND subcategory='surgery'") / one(medical), 2)
    for share_of in (["subcategory"], []):
        r = ask("What percentage of medical help was surgery, ever?", period=ALL, show_share=not share_of,
                share_of=share_of, filters={"category": "medical", "subcategory": "surgery"})
        assert r.steps["rows"][0][-1] == want


def test_a_person_as_the_part_is_divided_by_everyone():
    r = ask("What share of this year's payments went to Ahmed Al Mansoori?",
            person={"name": "Ahmed Al Mansoori"}, share_of=["person"])
    want = round(100 * one(PAID_2026 + " AND person_reference='P001'") / one(PAID_2026), 2)
    assert r.steps["rows"][0][-1] == want < 100 and r.answer.startswith(f"{want:g}% (Ahmed Al Mansoori (P001))")


def test_percentage_of_requests_by_tag_counts_each_request_once_in_the_total():
    r = ask("What percentage of requests were burn cases?", metrics=["request_count"], period=ALL,
            filters={"tags": ["burn"]}, share_of=["tags"])
    total = one("SELECT COUNT(*) FROM v_exec_assistance")
    assert r.steps["rows"][0][1] == total and r.steps["rows"][0][0] < total


@pytest.mark.parametrize("spec", [
    dict(filters=CASH),                                                     # no part named
    dict(filters={"category": "cash", "gender": "female"}),
    dict(filters={"gender": "female"}, group_by="category", show_share=True),   # "to women", split by another thing
    dict(metrics=["paid_count"], filters={"status": "paid"}, share_of=["status"]),
    dict(metrics=["approval_rate_pct"], filters={"status": "rejected"}),
    dict(period={"mode": "calendar_month", "month": 3, "year": 2026}, group_by="month", show_share=True),
    dict(metrics=["avg_gap_days"]),
    dict(metrics=["approved_aed", "requested_aed"], filters=CASH),
])
def test_without_a_certain_total_there_is_no_answer(spec):
    r = ask("What percentage went to women?", **spec)
    assert r.status == "unsupported" and "percentage" in r.answer and r.sql_calls == 0


def test_no_shape_can_show_a_filtered_share_of_itself():
    """Every filter dimension, grouped or not: asked for a percentage, never 100 and never silent."""
    for filters in (CASH, {"category": ["cash", "medical"]}, {"subcategory": "rent"}, {"gender": "female"},
                    {"tags": ["burn"]}):
        for group in ("none", "category", "subcategory", "person", "tag", "month", "year"):
            for share in (False, True):
                r = ask("What percentage was that?", period=ALL, filters=filters, group_by=group, show_share=share)
                if r.status == "answer" and share and group == "category" and "category" in filters:
                    assert sum(row[-1] for row in r.steps["rows"]) < 100
                elif r.status == "answer" and group == "none":
                    assert r.steps["rows"][0][-1] < 100, (filters, group)


def test_a_plain_breakdown_still_adds_up_to_100():
    r = ask("Break down this year's payments by category in percent", group_by="category", show_share=True)
    assert round(sum(row[-1] for row in r.steps["rows"]), 1) == 100.0


@pytest.mark.parametrize("question", [
    "How much money has Ahmed Al Mansoori received since registration?",
    "What has Ahmed Al Mansoori been paid over his lifetime with us?",
    "Total ever given to Ahmed Al Mansoori?",
    "كم استلم أحمد المنصوري منذ التسجيل؟",
])
def test_lifetime_totals(question):
    r = ask(question, person={"reference": "P001"}, period=ALL)
    assert r.steps["rows"] == [[47000]] and r.steps["resolved_period"]["start"] is None


def test_lifetime_and_combined_people():
    both = {"people": [{"name": "Ahmed Al Mansoori"}, {"name": "Fatima Al Zaabi"}]}
    r = ask("How much have Ahmed Al Mansoori and Fatima Al Zaabi received combined since registration?",
            period=ALL, **both)
    assert r.steps["rows"] == [[one("SELECT SUM(paid_amount) FROM v_exec_assistance WHERE is_paid=1 AND person_reference IN ('P001','P002')")]]
    r = ask("Break down what Ahmed Al Mansoori and Fatima Al Zaabi received by category this year.",
            group_by="category", **both)
    assert sorted(r.steps["rows"]) == [["cash", 7000], ["medical", 27000], ["office", 6000]]


def test_prompt_teaches_lifetime_share_and_combined():
    from app.prompt import render_prompt
    text = render_prompt()
    for words in ("since registration", "share_of", "their totals by category = group_by category"):
        assert words in text


def test_chips_after_a_share_still_compile():
    from app import suggestions
    spec = QuerySpec.model_validate({"person": None, "metrics": ["paid_aed"], "period": YEAR, "filters": CASH,
                                     "share_of": ["category"]})
    for key in suggestions.applicable(spec):
        compiler.run(suggestions.variant(spec, key))
