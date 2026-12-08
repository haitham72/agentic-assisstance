import json

import pytest

from app import agent
from conftest import canned

THIS_YEAR = {"mode": "preset", "preset": "this_year"}


@pytest.fixture(autouse=True)
def _fresh(db):
    agent.SESSIONS.clear()


def ask(**spec):
    spec.setdefault("person", None)
    spec.setdefault("metrics", [])
    spec.setdefault("period", {"mode": "preset", "preset": "all_time"})
    return agent.ask("s", "q", False, "fake", complete=canned(json.dumps(spec)))


def test_evidence_q001_lists_p001_nine_paid_requests():
    r = ask(person={"reference": "P001"}, metrics=["paid_count"])
    assert r.status == "answer" and r.evidence_calls == 1 and r.sql_calls == 2
    ev = r.evidence
    assert ev["total_records"] == 9 and len(ev["records"]) == 9
    assert all(x["status"] == "paid" and x["paid_aed"] > 0 and x["payment_voucher"] for x in ev["records"])
    assert all(x["person_reference"] == "P001" for x in ev["records"])
    assert sum(x["paid_aed"] for x in ev["records"]) == 47000
    created = [x["created"] for x in ev["records"]]
    assert created == sorted(created, reverse=True)
    assert set(ev["records"][0]) >= {"reference", "created", "category", "subcategory", "requested_aed", "approved_aed",
                                     "paid_aed", "status", "paid_date", "payment_voucher", "attachments"}
    assert ev["records"][0]["reference"].startswith("AssistanceReq/")
    assert all({"kind", "path", "caption"} == set(a) and a["path"].startswith("tiles/") for x in ev["records"] for a in x["attachments"])


def test_evidence_uses_period_filters_and_caps_at_20():
    r = ask(person={"reference": "P001"}, metrics=["paid_count"], period=THIS_YEAR, filters={"category": "medical"})
    assert r.evidence["total_records"] == 2 == len(r.evidence["records"])
    assert all(x["category"] == "medical" and x["paid_date"].startswith("2026") for x in r.evidence["records"])
    r = ask(metrics=["paid_count"], period=THIS_YEAR)
    assert len(r.evidence["records"]) == 20 and r.evidence["total_records"] > 20


def test_evidence_follows_first_metric_window_and_none_for_groups():
    r = ask(person={"reference": "P001"}, metrics=["rejected_count"])
    assert [x["status"] for x in r.evidence["records"]] == ["rejected"]
    r = ask(metrics=["paid_aed"], group_by="person", include_top_ties=True, period=THIS_YEAR)
    assert r.evidence is None and r.evidence_calls == 0 and r.block["kind"] == "bar"


def test_evidence_and_block_absent_unless_answer():
    r = agent.ask("s", "q", False, "fake", complete=canned(json.dumps(
        {"mode": "unsupported", "reason": "x", "person": None, "metrics": [], "period": {"mode": "preset", "preset": "all_time"}})))
    assert r.status == "unsupported" and r.evidence is None and r.block is None and r.evidence_calls == 0


def test_block_kpi():
    r = ask(person={"reference": "P001"}, metrics=["paid_count", "paid_aed"])
    b = r.block
    assert b["kind"] == "kpi" and b["title"] == "Paid grants" and b["subtitle"] == "All time"
    assert b["payload"] == {"value": 9, "unit": "grants", "secondary": [{"label": "Paid", "value": 47000, "unit": "AED"}]}
    r = ask(person={"reference": "P001"}, metrics=["paid_aed"], period=THIS_YEAR, compare_to="same_period_last_year")
    p = r.block["payload"]
    assert r.block["kind"] == "kpi" and p["value"] == 32000
    assert [s["value"] for s in p["secondary"]] == [15000, 17000, 113.33]
    assert r.block["subtitle"] == "2026-01-01 – 2026-12-07"


def test_block_bar_and_donut():
    r = ask(metrics=["paid_aed"], group_by="category", period=THIS_YEAR)
    b = r.block
    assert b["kind"] == "bar" and set(b["payload"]["labels"]) == {"cash", "medical", "office"} and b["payload"]["unit"] == "AED"
    r = ask(metrics=["paid_aed"], group_by="category", show_share=True, period=THIS_YEAR)
    assert r.block["kind"] == "donut"
    r = ask(metrics=["paid_aed"], group_by="person", limit=3, period=THIS_YEAR)
    assert r.block["payload"]["labels"][0].count("(P") == 1 and len(r.block["payload"]["values"]) == 3


def test_block_line():
    r = ask(person={"reference": "P001"}, metrics=["paid_aed", "paid_count"], group_by="month", period=THIS_YEAR)
    b = r.block
    assert b["kind"] == "line" and b["payload"]["x"][0] == "2026-01" and len(b["payload"]["series"]) == 2
    assert b["payload"]["series"][0]["values"][0] == 2500
    assert ask(metrics=["paid_aed"], group_by="year").block["kind"] == "line"


def test_block_timeline_list_and_gaps():
    r = ask(mode="list", person={"reference": "P001"}, limit=4)
    b = r.block
    assert b["kind"] == "timeline" and len(b["payload"]["items"]) == 4
    assert set(b["payload"]["items"][0]) == {"date", "label", "amount", "status"}
    assert r.evidence["total_records"] == 12
    r = ask(mode="gaps", person={"reference": "P001"}, period=THIS_YEAR)
    items = r.block["payload"]["items"]
    assert r.block["kind"] == "timeline" and items[0]["label"].startswith("first") and items[1]["label"].startswith("45 days")
    assert r.evidence["total_records"] == 6


def test_block_table_for_everything_else():
    r = ask(metrics=["paid_aed"], group_by="person", compare_to="same_period_last_year", limit=3, period=THIS_YEAR)
    assert r.block["kind"] == "table" and "paid_aed_pct_change" in r.block["payload"]["columns"]
    r = ask(metrics=["paid_count", "avg_gap_days"], group_by="person", period=THIS_YEAR,
            having=[{"metric": "paid_count", "op": "gte", "value": 2}, {"metric": "avg_gap_days", "op": "lt", "value": 14}])
    assert r.block["kind"] == "table" and r.block["payload"]["rows"][0][0] == "P007"
