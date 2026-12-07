import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import build_expected
from app import people
from app.compare import compare
from app.compiler import run
from app.db import ro_engine
from app.metrics import METRICS, _COLS
from app.schema import QuerySpec

EXPECTED = json.loads((Path(__file__).resolve().parent.parent / "golden" / "expected.json").read_text())


@pytest.fixture(scope="module")
def eng(built):
    e = ro_engine(built / "assistance.db")
    yield e
    e.dispose()


ALL_TIME = {"mode": "preset", "preset": "all_time"}


def spec(**kw):
    kw.setdefault("period", ALL_TIME)
    kw.setdefault("metrics", [])
    kw.setdefault("person", None)
    return QuerySpec.model_validate(kw)


def pid(eng, ref):
    return people.find_by_reference(ref, eng)[0]["person_id"]


def check(qid, result):
    ok, why = compare(EXPECTED[qid], result.rows)
    assert ok, f"{qid}: {why}; rows={result.rows}"


def test_expected_json_matches_a_fresh_oracle_run(built):
    assert build_expected.build(built / "assistance.db") == EXPECTED


def test_q001(eng):
    check("Q001", run(spec(person={"reference": "P001"}, metrics=["paid_count"]), pid(eng, "P001"), engine=eng))


def test_q011(eng):
    r = run(spec(person={"reference": "P001"}, metrics=["avg_gap_days"],
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    check("Q011", r)


@pytest.mark.parametrize("qid,preset", [("Q031", "this_year"), ("Q032", "this_month"),
                                        ("Q033", "last_year"), ("Q034", "last_month")])
def test_top_beneficiary(eng, qid, preset):
    r = run(spec(metrics=["paid_aed"], group_by="person", include_top_ties=True, order="desc",
                 limit=10, period={"mode": "preset", "preset": preset}), engine=eng)
    check(qid, r)
    assert r.columns == ["person_reference", "name_en", "paid_aed"]


@pytest.mark.parametrize("bad", [
    dict(metrics=["paid_count"], bogus=1),
    dict(metrics=["paid_count", "made_up_metric"]),
    dict(metrics=["paid_count"], limit=201),
    dict(metrics=["paid_count"], limit=0),
    dict(metrics=[]),
    dict(metrics=["paid_count"] * 2),
    dict(metrics=["paid_count", "paid_aed", "net_paid_aed", "refunded_aed", "request_count"]),
    dict(metrics=["paid_count"], filters={"status": "weird"}),
    dict(metrics=["paid_count"], filters={"amount": 5}),
    dict(metrics=["paid_count"], group_by="name_en"),
    dict(metrics=["paid_count"], person={"reference": "P001", "name": "x"}),
    dict(metrics=["paid_count"], person={"reference": "001"}),
    dict(metrics=["paid_count"], period={"mode": "preset", "preset": "next_year"}),
    dict(metrics=["paid_count"], view="v_exec_people"),
    dict(mode="list", group_by="person"),
    dict(metrics=["paid_count"], period=None),
])
def test_bad_specs_rejected(bad):
    with pytest.raises(ValidationError):
        QuerySpec.model_validate(bad)


def test_empty_results(eng):
    r = run(spec(metrics=["paid_count", "paid_aed", "largest_paid_aed", "distinct_recipients"]),
            pid(eng, "P004"), engine=eng)
    assert r.rows == [[0, 0, 0, 0]]
    r = run(spec(metrics=["paid_count"]), pid(eng, "P004"), engine=eng)
    assert r.rows == [[0]]


@pytest.mark.parametrize("ref", ["P003", "P002"])
def test_gap_is_null_with_fewer_than_two_grants(eng, ref):
    r = run(spec(metrics=["avg_gap_days", "min_gap_days", "max_gap_days"],
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, ref), engine=eng)
    assert r.rows == [[None, None, None]]


def test_p001_gap_stats(eng):
    r = run(spec(metrics=["min_gap_days", "max_gap_days", "avg_gap_days"],
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    assert r.rows == [[0, 153, 64.0]]


def test_person_period_filters_and_refunds(eng):
    r = run(spec(metrics=["paid_aed", "refunded_aed", "net_paid_aed"],
                 period={"mode": "calendar_year", "year": 2026}), pid(eng, "P001"), engine=eng)
    assert r.rows == [[32000, 750, 31250]]
    r = run(spec(metrics=["paid_count"], filters={"category": "medical"}), pid(eng, "P001"), engine=eng)
    assert r.rows == [[3]]


def test_pending_ignores_period(eng):
    a = run(spec(metrics=["pending_count"]), engine=eng).rows
    b = run(spec(metrics=["pending_count"], period={"mode": "preset", "preset": "last_year"}), engine=eng).rows
    assert a == b and a[0][0] > 0


def test_group_by_year_chronological_and_month(eng):
    r = run(spec(metrics=["paid_aed"], person={"reference": "P001"}, group_by="year"), pid(eng, "P001"), engine=eng)
    assert r.columns == ["year", "paid_aed"]
    assert r.rows == [[2025, 3000 + 5000 + 7000], [2026, 2500 + 5000 + 1500 + 6000 + 14000 + 3000]]
    r = run(spec(metrics=["paid_count"], person={"reference": "P001"}, group_by="month",
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    assert r.rows[0] == ["2026-01", 1] and ["2026-03", 2] in r.rows


def test_list_mode_newest_first_and_truncation(eng):
    r = run(spec(mode="list", person={"reference": "P001"}, limit=5), pid(eng, "P001"), engine=eng)
    assert len(r.rows) == 5 and r.truncated
    dates = [row[r.columns.index("requested_date")] for row in r.rows]
    assert dates == sorted(dates, reverse=True)
    r = run(spec(mode="list", person={"reference": "P001"}, limit=200), pid(eng, "P001"), engine=eng)
    assert len(r.rows) == 12 and not r.truncated
    assert "refunded_amount" in r.columns


def test_person_required_when_spec_has_person():
    with pytest.raises(ValueError):
        run(spec(person={"reference": "P001"}, metrics=["paid_count"]))


def test_sql_is_parameterised(eng):
    r = run(spec(person={"reference": "P001"}, metrics=["paid_count"], filters={"category": "cash"},
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    assert "cash" not in r.sql_text and "2026" not in r.sql_text and "now" not in r.sql_text.lower()
    assert "cash" in r.params.values()


def test_every_metric_runs(eng):
    for name in METRICS:
        run(spec(metrics=[name]), engine=eng)
        run(spec(metrics=[name], group_by="person", limit=5), engine=eng)


def test_top_ties_returns_every_tied_row():
    e = create_engine("sqlite://", poolclass=StaticPool)
    cols = ", ".join(f"{c} {'INTEGER' if t.__name__ == 'Integer' else 'TEXT'}" for c, t in _COLS.items())
    with e.begin() as c:
        c.exec_driver_sql(f"CREATE TABLE v_exec_assistance ({cols})")
        for i, (p, amt) in enumerate([("P2", 100), ("P1", 100), ("P3", 50), ("P1", 0)]):
            c.execute(text("INSERT INTO v_exec_assistance (assistance_id, reference, person_id, person_reference,"
                           " name_en, paid_amount, is_paid, paid_date) VALUES (:i, :r, :p, :p, :p, :a, :ip, '2026-03-01')"),
                      dict(i=i, r=f"R{i}", p=p, a=amt, ip=1 if amt else 0))
    s = spec(metrics=["paid_aed"], group_by="person", include_top_ties=True, order="desc")
    r = run(s, engine=e)
    assert [row[0] for row in r.rows] == ["P1", "P2"]            # tie-break: person_reference
    r = run(spec(metrics=["paid_aed"], group_by="person"), engine=e)
    assert [row[0] for row in r.rows] == ["P1", "P2", "P3"]


def test_period_is_required():
    with pytest.raises(ValidationError):
        QuerySpec.model_validate({"metrics": ["paid_count"]})
    with pytest.raises(ValidationError):
        QuerySpec.model_validate({"period": ALL_TIME})
    assert "period" in QuerySpec.model_json_schema()["required"]


def test_compare_same_period_last_year_q071(eng):
    r = run(spec(person={"reference": "P001"}, metrics=["paid_aed"], compare_to="same_period_last_year",
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    assert r.columns == ["paid_aed", "paid_aed_previous", "paid_aed_difference", "paid_aed_pct_change"]
    check("Q071", r)


def test_compare_previous_period_and_null_pct(eng):
    r = run(spec(metrics=["paid_count"], person={"reference": "P004"}, compare_to="previous_period",
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P004"), engine=eng)
    assert r.rows == [[0, 0, 0, None]]
    r = run(spec(person={"reference": "P001"}, metrics=["paid_count"], compare_to="previous_period",
                 period={"mode": "preset", "preset": "last_year"}), pid(eng, "P001"), engine=eng)
    assert r.rows == [[3, 0, 3, None]]          # 2025 vs 2024: previous is 0 -> NULL pct


def test_compare_grouped(eng):
    r = run(spec(metrics=["paid_aed"], group_by="person", compare_to="same_period_last_year", limit=3,
                 period={"mode": "preset", "preset": "this_year"}), engine=eng)
    assert len(r.rows) == 3 and r.columns[:2] == ["person_reference", "name_en"]
    for row in r.rows:
        d = dict(zip(r.columns, row))
        assert d["paid_aed_difference"] == d["paid_aed"] - d["paid_aed_previous"]


@pytest.mark.parametrize("bad", [
    dict(metrics=["paid_aed"], compare_to="previous_period"),                                    # all_time
    dict(metrics=["avg_gap_days"], compare_to="previous_period", period={"mode": "preset", "preset": "this_year"}),
    dict(metrics=["pending_count"], compare_to="previous_period", period={"mode": "preset", "preset": "this_year"}),
    dict(metrics=["paid_aed"], compare_to="previous_period", group_by="month", period={"mode": "preset", "preset": "this_year"}),
    dict(mode="list", compare_to="previous_period", period={"mode": "preset", "preset": "this_year"}),
    dict(metrics=["paid_aed"], compare_to="last_decade", period={"mode": "preset", "preset": "this_year"}),
])
def test_bad_compare_rejected(bad):
    bad = {"person": None, "metrics": [], **bad}
    bad.setdefault("period", ALL_TIME)
    with pytest.raises(ValidationError):
        QuerySpec.model_validate(bad)


def test_show_share_q060(eng):
    r = run(spec(metrics=["paid_aed"], group_by="category", show_share=True,
                 period={"mode": "preset", "preset": "this_year"}), engine=eng)
    assert r.columns == ["category", "paid_aed", "pct_of_total"]
    check("Q060", r)
    assert abs(sum(row[2] for row in r.rows) - 100) < 0.05
    r = run(spec(metrics=["paid_aed"], group_by="person", show_share=True, include_top_ties=True,
                 period={"mode": "preset", "preset": "this_year"}), engine=eng)
    assert r.columns[-1] == "pct_of_total" and len(r.rows) == 1


@pytest.mark.parametrize("bad", [
    dict(metrics=["paid_aed"], show_share=True),                                  # no group_by
    dict(metrics=["avg_gap_days"], show_share=True, group_by="person"),
    dict(metrics=["paid_aed"], show_share=True, group_by="person", compare_to="previous_period",
         period={"mode": "preset", "preset": "this_year"}),
    dict(mode="list", show_share=True),
])
def test_bad_share_rejected(bad):
    bad = {"person": None, "metrics": [], "period": ALL_TIME, **bad}
    with pytest.raises(ValidationError):
        QuerySpec.model_validate(bad)


def test_approval_rate_q069(eng):
    r = run(spec(metrics=["approval_rate_pct"], period={"mode": "preset", "preset": "this_year"}), engine=eng)
    check("Q069", r)
    r = run(spec(metrics=["approval_rate_pct"], person={"reference": "P004"}), pid(eng, "P004"), engine=eng)
    assert r.rows == [[0.0]]           # P004: one rejected request, nothing approved


def test_approval_rate_null_when_no_decisions(eng):
    r = run(spec(metrics=["approval_rate_pct"], period={"mode": "absolute", "start": "2030-01-01", "end": "2030-02-01"}), engine=eng)
    assert r.rows == [[None]]


def test_having_q083(eng):
    r = run(spec(metrics=["paid_count", "avg_gap_days"], group_by="person", order="desc",
                 period={"mode": "preset", "preset": "this_year"},
                 having=[{"metric": "paid_count", "op": "gte", "value": 2},
                         {"metric": "avg_gap_days", "op": "lt", "value": 14}]), engine=eng)
    check("Q083", r)
    assert r.rows == [["P007", "Khalid Al Suwaidi", 3, 8.5]]


def test_having_on_unselected_metric_and_ops(eng):
    base = dict(metrics=["paid_aed"], group_by="person", period={"mode": "preset", "preset": "this_year"}, limit=200)
    all_ = run(spec(**base), engine=eng).rows
    gt = run(spec(**base, having=[{"metric": "paid_count", "op": "gt", "value": 3}]), engine=eng).rows
    assert 0 < len(gt) < len(all_)
    eq = run(spec(**base, having=[{"metric": "paid_aed", "op": "eq", "value": all_[0][2]}]), engine=eng).rows
    assert eq[0][2] == all_[0][2]
    lte = run(spec(**base, having=[{"metric": "paid_aed", "op": "lte", "value": 0}]), engine=eng).rows
    assert lte == []


@pytest.mark.parametrize("bad", [
    dict(metrics=["paid_count"], having=[{"metric": "paid_count", "op": "gt", "value": 1}]),    # no group_by
    dict(metrics=["paid_count"], group_by="person", having=[{"metric": "paid_count", "op": "ge", "value": 1}]),
    dict(metrics=["paid_count"], group_by="person", having=[{"metric": "nope", "op": "gt", "value": 1}]),
    dict(metrics=["paid_count"], group_by="person", having=[{"metric": "paid_count", "op": "gt", "value": "1"}]),
    dict(metrics=["paid_count"], group_by="person", having=[{"metric": "paid_count", "op": "gt", "value": 1, "x": 1}]),
])
def test_bad_having_rejected(bad):
    bad = {"person": None, "period": ALL_TIME, **bad}
    with pytest.raises(ValidationError):
        QuerySpec.model_validate(bad)


def test_gaps_mode_q016(eng):
    r = run(spec(mode="gaps", person={"reference": "P001"}, period={"mode": "preset", "preset": "this_year"}),
            pid(eng, "P001"), engine=eng)
    assert r.columns == ["paid_date", "gap_days"]
    check("Q016", r)
    r = run(spec(mode="gaps", person={"reference": "P001"}, period={"mode": "preset", "preset": "this_year"},
                 filters={"category": "medical"}), pid(eng, "P001"), engine=eng)
    assert r.rows == [["2026-03-01", None], ["2026-11-15", 259]]       # gaps between medical grants only
    r = run(spec(mode="gaps", person={"reference": "P003"}, period={"mode": "preset", "preset": "this_year"}),
            pid(eng, "P003"), engine=eng)
    assert r.rows == []


def test_gaps_mode_needs_person():
    with pytest.raises(ValidationError):
        QuerySpec.model_validate({"mode": "gaps", "person": None, "metrics": [], "period": ALL_TIME})


def test_first_last_paid_date_q007_q008(eng):
    r = run(spec(person={"reference": "P001"}, metrics=["first_paid_date"]), pid(eng, "P001"), engine=eng)
    check("Q007", r)
    r = run(spec(person={"reference": "P001"}, metrics=["last_paid_date"]), pid(eng, "P001"), engine=eng)
    check("Q008", r)
    r = run(spec(metrics=["first_paid_date", "last_paid_date"], person={"reference": "P004"}), pid(eng, "P004"), engine=eng)
    assert r.rows == [[None, None]]
    r = run(spec(metrics=["last_paid_date"], group_by="person", limit=2), engine=eng)
    assert r.rows[0][2] is not None


def test_follow_up_oracles_q093_q094(eng):
    r = run(spec(person={"reference": "P001"}, metrics=["avg_gap_days"], period={"mode": "preset", "preset": "this_year"}),
            pid(eng, "P001"), engine=eng)
    check("Q093", r)
    r = run(spec(person={"reference": "P001"}, metrics=["avg_gap_days"], filters={"category": "medical"},
                 period={"mode": "preset", "preset": "this_year"}), pid(eng, "P001"), engine=eng)
    check("Q094", r)


def test_screen_filters_and_status_metrics(eng):
    from sqlalchemy import text
    with eng.connect() as c:
        office = c.execute(text("select count(*) from purchases where category='office' and paid_amount>0")).scalar()
        on_hold = c.execute(text("select count(*) from purchases where status='on_hold'")).scalar()
        egy = c.execute(text("select count(*) from v_exec_assistance where nationality='Egypt' and is_paid=1")).scalar()
        women = c.execute(text("select count(*) from v_exec_assistance where gender='female' and is_paid=1")).scalar()
        partial = c.execute(text("select count(*) from purchases where approved_amount>0 and approved_amount<requested_amount")).scalar()
    assert run(spec(metrics=["paid_count"], filters={"category": "office"}), engine=eng).rows == [[office]]
    assert run(spec(metrics=["on_hold_count"]), engine=eng).rows == [[on_hold]] and on_hold > 0
    assert run(spec(metrics=["paid_count"], filters={"nationality": "Egypt"}), engine=eng).rows == [[egy]]
    assert run(spec(metrics=["paid_count"], filters={"gender": "female"}), engine=eng).rows == [[women]]
    assert run(spec(metrics=["partial_approval_count"]), engine=eng).rows == [[partial]]


def test_person_by_emirates_id_spec_validates():
    QuerySpec.model_validate({"person": {"emirates_id": "784-1986-1625047-4"}, "metrics": ["paid_count"], "period": ALL_TIME})
    with pytest.raises(ValidationError):
        QuerySpec.model_validate({"person": {"emirates_id": "1625047"}, "metrics": ["paid_count"], "period": ALL_TIME})
