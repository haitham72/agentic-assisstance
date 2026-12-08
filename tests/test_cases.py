import csv
import json
import sqlite3
from datetime import datetime

import pytest

import enrich_cases
import generate_data
import load_data
from app import case_truth as ct
from app.compiler import run
from app.db import ro_engine
from app.schema import QuerySpec

ALL = {"mode": "preset", "preset": "all_time"}


def rd(d, name):
    with open(d / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def eng(built):
    return ro_engine(built / "assistance.db")


def spec(**kw):
    kw.setdefault("person", None); kw.setdefault("period", ALL)
    return QuerySpec.model_validate(kw)


def test_severity_rules_follow_the_table():
    h = {"marital_status": "divorced", "children_count": 3, "children_age_bands": ["0-5"], "other_dependents": [],
         "spouse_status": None, "monthly_expenses_aed": None, "liquid_savings_aed": 0, "employment_status": "unemployed",
         "occupation": "Cleaner", "monthly_income_aed": 0, "income_frequency": "unknown", "housing_tenure": "renting",
         "emirate": "dubai", "area": "Deira"}
    t = ct.case_truth("x", "rent", "cash", 9000, datetime(2026, 3, 1), 1, h)
    t["housing"]["eviction_risk"] = "notice_received"
    t["need"].update(deadline_date="2026-03-05", deadline_kind="eviction")
    level, reasons = ct.severity(t, datetime(2026, 3, 1))
    assert level == 5 and "U5_deadline_within_7_days" in reasons and "V5_no_or_very_low_income_with_dependents" in reasons
    # one child, lost job, savings, loan overdue: moderate (INTAKE worked example 2)
    h2 = {**h, "marital_status": "single", "children_count": 1, "monthly_income_aed": 5000, "liquid_savings_aed": 6000,
          "employment_status": "employed"}
    t2 = ct.case_truth("y", "debt", "cash", 5000, datetime(2026, 3, 1), 1, h2)
    t2["need"].update(deadline_date=None, deadline_kind=None)
    t2["finances"]["debts"][0]["months_overdue"] = 1
    assert ct.severity(t2, datetime(2026, 3, 1))[0] == 3


def test_severity_ignores_protected_attributes():
    import inspect
    code = lambda f: inspect.getsource(f).split('"""')[2]          # drop the docstring
    src = code(ct.severity) + code(ct.tags)
    for word in ("gender", "nationality", "religion", "language", "lang"):
        assert word not in src.lower()


def test_truth_is_consistent_per_person_and_with_subcategory(built):
    truth = {r["purchase_reference"]: json.loads(r["profile_json"]) for r in rd(built, "case_truth.csv")}
    purchases = {r["reference"]: r for r in rd(built, "purchases.csv")}
    assert set(truth) == set(purchases)
    by_person = {}
    for ref, t in truth.items():
        p = purchases[ref]
        assert t["subcategory"] == p["subcategory"] and t["category"] == p["category"]
        if t["subcategory"] in ("treatment", "medication", "surgery", "rehabilitation"):
            assert t["health"]["conditions"] and t["cause"]["primary_cause"] == "medical"
            assert t["health"]["treatment_cost_aed"] == int(p["requested_amount"])
        if t["subcategory"] == "job_loss":
            assert t["employment"]["employment_status"] == "unemployed" and t["employment"]["unemployed_since"]
        if t["subcategory"] == "rent":
            assert t["finances"]["debts"][0]["type"] == "rent_arrears"
        if t["need"]["amount_stated_aed"] is not None:
            assert t["need"]["amount_stated_aed"] == int(p["requested_amount"])
        assert datetime.fromisoformat(t["cause"]["event_date"]) < datetime.fromisoformat(p["requested_at"])
        by_person.setdefault(p["person_reference"], []).append(t["household"]["marital_status"])
    assert all(len(set(v)) == 1 for v in by_person.values())     # same person, same household in every request
    sev = rd(built, "case_truth.csv")
    assert {int(r["severity"]) for r in sev} <= {1, 2, 3, 4, 5} and len({r["severity"] for r in sev}) >= 3


def test_tags_vocabulary_and_derivation(built, eng):
    tags = rd(built, "request_tags.csv")
    assert {t["tag"] for t in tags} <= set(ct.TAGS) and len({t["tag"] for t in tags}) >= 25 and 30 <= len(ct.TAGS) <= 40
    assert {"burn", "fracture", "car_accident", "divorced", "widowed", "single_parent", "eviction"} <= set(ct.TAGS)
    truth = {r["purchase_reference"]: json.loads(r["profile_json"]) for r in rd(built, "case_truth.csv")}
    got = {}
    for t in tags:
        got.setdefault(t["purchase_reference"], set()).add(t["tag"])
    for ref, t in truth.items():
        assert got.get(ref, set()) == set(ct.tags(t))
    # exact counts through the engine, not RAG guesses
    burn = sum(1 for t in tags if t["tag"] == "burn")
    assert burn > 0
    assert run(spec(metrics=["request_count"], filters={"tags": ["burn"]}), engine=eng).rows == [[burn]]
    both = {r for r, s in got.items() if {"divorced", "single_parent"} <= s}
    assert run(spec(metrics=["request_count"], filters={"tags": ["divorced", "single_parent"]}), engine=eng).rows == [[len(both)]]


def test_top_issues_for_divorced_women(built, eng):
    r = run(spec(metrics=["request_count"], group_by="tag", filters={"tags": ["divorced"], "gender": "female"}), engine=eng)
    assert r.columns == ["tag", "request_count"] and r.rows[0][0] == "divorced"
    con = sqlite3.connect(f"file:{built / 'assistance.db'}?mode=ro", uri=True)
    n = con.execute("select count(*) from v_exec_assistance a where gender='female' and exists "
                    "(select 1 from request_tags t where t.request_id=a.assistance_id and t.tag='divorced')").fetchone()[0]
    assert r.rows[0][1] == n and r.rows == sorted(r.rows, key=lambda x: (-x[1], x[0]))
    p = con.execute("select count(distinct a.person_id) from v_exec_assistance a where gender='female' and exists "
                    "(select 1 from request_tags t where t.request_id=a.assistance_id and t.tag='divorced')").fetchone()[0]
    assert run(spec(metrics=["distinct_people"], filters={"tags": ["divorced"], "gender": "female"}), engine=eng).rows == [[p]]


def _is_case_link(a):
    return a["id"] == enrich_cases._uid(f"att-{a['purchase_reference']}-{a['path']}")


def test_spread_attachments_match_subcategory_and_tags(built):
    purchases = {r["reference"]: r for r in rd(built, "purchases.csv")}
    tags = {}
    for r in rd(built, "request_tags.csv"):
        tags.setdefault(r["purchase_reference"], set()).add(r["tag"])
    manifest = {t["tile"]: t for t in json.load(open(generate_data.__file__.replace("scripts/generate_data.py", "seed/attachments/manifest.json")))}
    spread = [a for a in rd(built, "attachments.csv") if not _is_case_link(a)]
    refs = {a["purchase_reference"] for a in spread}
    assert len(refs) > 0.6 * len(purchases)                                   # most requests now show documents
    for a in spread:
        p, t = purchases[a["purchase_reference"]], manifest[a["path"]]
        assert p["has_documents"] == "1" and p["subcategory"] in t["subcategories"] and a["caption"] == t["caption"]
        assert all(tag in tags.get(p["reference"], set()) for w, tag in enrich_cases.TILE_FACTS if w in t["caption"].lower())


def test_attachment_cases_link_to_one_person_each(built):
    purchases = {r["reference"]: r for r in rd(built, "purchases.csv")}
    att = [a for a in rd(built, "attachments.csv") if _is_case_link(a)]       # the 45 story-case links
    manifest = json.load(open(generate_data.__file__.replace("scripts/generate_data.py", "seed/attachments/manifest.json")))
    assert len(att) == len(manifest) == 45
    by_case = {}
    for a, t in zip(sorted(att, key=lambda a: a["path"]), sorted(manifest, key=lambda t: t["tile"])):
        assert a["path"] == t["tile"] and a["caption"] == t["caption"]
        by_case.setdefault(t["case_id"], []).append(purchases[a["purchase_reference"]])
    assert len(by_case) == 13
    g01 = by_case["g01_accident_full"]
    assert len({p["person_reference"] for p in g01}) == 1
    assert {p["subcategory"] for p in g01} == {"vehicle_repair", "treatment", "job_loss"}
    persons = [{p["person_reference"] for p in v} for v in by_case.values()]
    assert all(len(p) == 1 for p in persons) and len(set().union(*persons)) == 13       # one person per case
    for v in by_case.values():
        assert all("2025-01-01" <= p["requested_at"] < "2025-04-01" for p in v)
        assert all(p["has_documents"] == "1" and p["person_reference"] not in ("P001", "P002", "P003", "P004", "P005", "P006") for p in v)
    for name in ("g02_r1_surgery", "g03_r2_rent", "g05_r2_small_business_supplies"):
        assert {p["subcategory"] for p in by_case[name]} == {name.split("_", 2)[2]}


def test_stories_filled_for_every_request(built):
    ps = rd(built, "purchases.csv")
    assert all(p["story"] and "{amount}" not in p["story"] and "{children}" not in p["story"] for p in ps)
    assert 0.3 < sum(1 for p in ps if any("؀" <= c <= "ۿ" for c in p["story"])) / len(ps) < 0.5


def test_story_briefs(tmp_path):
    generate_data.generate(tmp_path, briefs_dir=tmp_path / "seed")
    briefs = [json.loads(l) for l in (tmp_path / "seed" / "story_briefs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(briefs) == 300 and len({b["brief_id"] for b in briefs}) == 300
    purchases = {r["id"]: r for r in rd(tmp_path, "purchases.csv")}
    assert all(b["request_id"] in purchases for b in briefs) and len({b["request_id"] for b in briefs}) == 300
    assert set(b["lang"] for b in briefs) == {"en", "ar"} and 0.3 < sum(b["lang"] == "ar" for b in briefs) / 300 < 0.5
    lens = [b["length"] for b in briefs]
    assert 0.1 < lens.count("short") / 300 < 0.3 and 0.3 < lens.count("medium") / 300 < 0.5 and 0.3 < lens.count("long") / 300 < 0.5
    assert {b["style"] for b in briefs} == {"facebook_post", "letter", "voice_note", "terse"}
    assert len({purchases[b["request_id"]]["subcategory"] for b in briefs}) == 15
    n_facts = {"short": (3, 4), "medium": (6, 8), "long": (9, 12)}
    truth = {r["purchase_reference"]: json.loads(r["profile_json"]) for r in rd(tmp_path, "case_truth.csv")}
    ref_of = {p["id"]: p["reference"] for p in purchases.values()}
    for b in briefs:
        lo, hi = n_facts[b["length"]]
        assert lo - 3 <= len(b["facts"]) <= hi and set(b["omit"]).isdisjoint(b["facts"])
        t = truth[ref_of[b["request_id"]]]
        for path, value in b["facts"].items():
            a, k = path.split(".")
            assert t[a][k] == value                           # facts carry the real numbers
    att_ids = {purchases[next(p["id"] for p in purchases.values() if p["reference"] == a["purchase_reference"])]["id"]
               for a in rd(tmp_path, "attachments.csv") if _is_case_link(a)}
    assert att_ids <= {b["request_id"] for b in briefs}                       # every attached request has a brief
    assert sum(1 for b in briefs if b["documents"]) == len(att_ids)
    again = tmp_path / "again"
    generate_data.generate(again, briefs_dir=again / "seed")
    assert (again / "seed" / "story_briefs.jsonl").read_bytes() == (tmp_path / "seed" / "story_briefs.jsonl").read_bytes()


def test_long_stories_loader_prefers_the_long_story(tmp_path, built):
    pid = rd(built, "purchases.csv")[0]["id"]
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "long_stories.jsonl").write_text(json.dumps({"brief_id": "B0001", "request_id": pid, "lang": "en", "text": "A very long story."}) + "\n")
    db = tmp_path / "l.db"
    load_data.load(built, db, seed_dir=seed)
    con = sqlite3.connect(db)
    assert con.execute("select story from purchases where id=?", (pid,)).fetchone()[0] == "A very long story."
    assert con.execute("select count(*) from purchases where story='A very long story.'").fetchone()[0] == 1
    load_data.load(built, db, seed_dir=tmp_path / "nothing")       # no file: templates stay
    assert sqlite3.connect(db).execute("select story from purchases where id=?", (pid,)).fetchone()[0] != "A very long story."


def test_new_tables_and_prior_facts_unchanged(built, eng):
    from sqlalchemy import text
    with eng.connect() as c:
        assert c.execute(text("select count(*) from case_truth")).scalar() == 1210
        assert c.execute(text("select count(*) from person_profiles")).scalar() == 80
        assert c.execute(text("select count(*) from attachments")).scalar() == len(rd(built, "attachments.csv"))
    assert sum(_is_case_link(a) for a in rd(built, "attachments.csv")) == 45
    assert run(spec(person={"reference": "P001"}, metrics=["paid_count", "paid_aed"]),
               engine=eng, person_id=_pid(eng)).rows == [[9, 47000]]


def _pid(eng):
    from app import people
    return people.find_by_reference("P001", eng)[0]["person_id"]
