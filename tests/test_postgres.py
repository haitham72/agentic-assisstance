"""Postgres parity (hosted database). Skipped unless TEST_POSTGRES_URL points at a THROWAWAY Postgres whose user is
not a superuser (see compose.hosted.yml):  TEST_POSTGRES_URL=postgresql://app_owner:...@db:5432/demo pytest"""
import json
import os
import re
from datetime import date
from pathlib import Path

import pytest

import build_expected
import load_data
from app import agent, bench, db as appdb, people, screens

URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="needs TEST_POSTGRES_URL")
ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "people_assistance_test"


@pytest.fixture(scope="module")
def pg(built):
    mp = pytest.MonkeyPatch()
    mp.setenv("DB_SCHEMA", SCHEMA)
    url = re.sub(r"^postgresql://", "postgresql+psycopg://", URL)
    counts = load_data.load_postgres(url, built)
    assert load_data.load_postgres(url, built) == counts                    # safe to repeat
    assert load_data.load_postgres(url, built, if_missing=True) is None
    engine = appdb.pg_engine(url)
    yield engine
    engine.dispose()
    mp.undo()


def use(monkeypatch, pg, built, postgres):
    """Point the whole app at Postgres or back at the SQLite build."""
    monkeypatch.setenv("DB_SCHEMA", SCHEMA)
    monkeypatch.setattr(appdb, "DB_PATH", built / "assistance.db")
    monkeypatch.setattr(appdb, "postgres_url", (lambda: str(pg.url.render_as_string(False))) if postgres else (lambda: None))
    if postgres:
        monkeypatch.setitem(appdb._ENGINES, str(pg.url.render_as_string(False)), pg)
    people._directory.clear(), people._indexes.clear()


def rows(pg, sql):
    with pg.connect() as c:
        return [list(r) for r in c.exec_driver_sql(sql.replace("%", "%%"))]


def test_owner_is_not_a_superuser_and_other_apps_are_untouched(pg):
    assert rows(pg, "SELECT rolsuper FROM pg_roles WHERE rolname = current_user") == [[False]]
    assert rows(pg, "SELECT id, note FROM public.people") == [[1, "another app"]]
    assert rows(pg, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'") == [["people"]]


def test_query_connections_are_read_only(pg):
    from sqlalchemy.exc import InternalError
    with pytest.raises(InternalError, match="read-only"):
        with pg.connect() as c:
            c.exec_driver_sql("DELETE FROM refunds")


@pytest.mark.parametrize("name", ["public", "auth", "pg_catalog", "Bad-Name", 'x"; drop'])
def test_shared_or_odd_schema_names_are_refused(monkeypatch, name):
    monkeypatch.setenv("DB_SCHEMA", name)
    with pytest.raises(ValueError):
        appdb.schema_name()


def test_oracle_sql_gives_the_expected_answers_on_postgres(pg):
    """The hand-written oracle, translated only where SQLite has its own date and format functions."""
    from sqlalchemy.exc import ProgrammingError
    admin = appdb.pg_engine(str(pg.url.render_as_string(False)), read_only=False)
    wrong = {}
    with admin.connect() as c:          # helper functions live in a transaction that is rolled back
        c.exec_driver_sql("CREATE FUNCTION julianday(date) RETURNS int AS $$ SELECT $1 - date '2000-01-01' $$ LANGUAGE sql")
        for qid, kind, sql in build_expected.parse((ROOT / "golden" / "oracle.sql").read_text(encoding="utf-8")):
            sql = re.sub(r"printf\('2026-%02d', m\.n\)", "'2026-' || lpad(m.n::text, 2, '0')", sql)
            sql = sql.rstrip().rstrip(";").replace("%", "%%")
            try:
                with c.begin_nested():
                    result = c.exec_driver_sql(sql).fetchall()
            except ProgrammingError as e:       # Postgres wants pe's own key in GROUP BY where pe's columns are read
                assert "GROUP BY" in str(e), qid
                result = c.exec_driver_sql(re.sub(r"GROUP BY [pg]\.person_id", "GROUP BY pe.id", sql)).fetchall()
            got = [[v.isoformat() if isinstance(v, date) else v for v in r] for r in result]
            want = json.loads((ROOT / "golden" / "expected.json").read_text(encoding="utf-8"))[qid]
            have = ({"kind": kind, "values": got[0]} if kind == "value" else
                    {"kind": kind, "candidates": [r[0] for r in got]} if kind == "clarify" else {"kind": kind, "rows": got})
            if have != want:
                wrong[qid] = (have, want)
        c.rollback()
    admin.dispose()
    assert not wrong


def replay(specs):
    """Run every scored golden question through the whole app with the model's recorded output."""
    questions = {q["id"]: q for q in bench.load_questions()}
    expected = bench.load_expected()
    out = {}
    for chain in bench.plan(sorted(expected)):
        agent.SESSIONS.clear()
        for qid in chain:
            def complete(messages, schema, thinking, model=None, qid=qid):
                return {"content": json.dumps({"person": None, "period": {"mode": "preset", "preset": "all_time"},
                                               "metrics": [], **specs[qid]}), "model": "replay", "ms": 0}
            res = agent.ask("replay", questions[qid]["question"], 0, "replay", complete=complete)
        steps = res.steps
        out[chain[-1]] = (bench.judge(expected[chain[-1]], res), res.status, steps.get("columns"), steps.get("rows"),
                          res.answer, res.block, res.evidence, res.spoken_summary)
    return out


def test_every_recorded_answer_is_identical_on_postgres(pg, built, monkeypatch):
    specs = json.loads((ROOT / "golden" / "replay_luna.json").read_text(encoding="utf-8"))
    use(monkeypatch, pg, built, False)
    lite = replay(specs)
    use(monkeypatch, pg, built, True)
    post = replay(specs)
    people._directory.clear(), people._indexes.clear()
    # == treats 0.0 and 0 alike: SQLite's julianday() differences are floats, Postgres date differences are integers.
    differences = {q: (lite[q], post[q]) for q in lite if lite[q] != post[q]}
    print(f"replay: {sum(v[0][0] for v in post.values())}/{len(post)} pass on Postgres")
    assert not differences


def test_screens_search_and_name_matching_are_identical_on_postgres(pg, built, monkeypatch):
    def snapshot():
        everyone = screens.search_people(None)
        out = [screens.home(), everyone]
        for q in ["ahmed", "AHMED", "Al Mans", "أحمد", "احمد", "فاطمة", "P00", "784-19", "2026/11", "zzz"]:
            out += [screens.list_requests(q=q, limit=200), screens.search_people(q)]
        for status in screens.STATUSES:
            out.append(screens.list_requests(status=status, category="medical"))
        for ref in ["P001", "P004", "P013"]:
            for rng in screens.RANGES:
                out.append(screens.person_profile(ref, rng))
        for card in screens.list_requests(limit=30)["items"]:
            out.append(screens.request_detail(card["id"]))
        for name in ["Saeed", "sara al hashimi", "roshet al ketbe", "احمد المنصوري", "أحمد المنصورى", "فاطمه", "Ali", "kaled", "nobody"]:
            out.append(people.lookup_many([type("N", (), {"name": name})()]))
            out.append(people.find_by_name(name))
        return json.loads(json.dumps(out, default=str, ensure_ascii=False))

    use(monkeypatch, pg, built, False)
    lite = snapshot()
    use(monkeypatch, pg, built, True)
    post = snapshot()
    people._directory.clear(), people._indexes.clear()
    assert lite == post


def test_shares_are_identical_on_postgres(pg, built, monkeypatch):
    from app import compiler
    from app.schema import QuerySpec
    year = {"mode": "preset", "preset": "this_year"}
    specs = [dict(filters={"category": "cash"}, share_of=["category"]),
             dict(filters={"category": "cash"}, group_by="category", show_share=True),
             dict(filters={"category": "medical", "subcategory": "surgery"}, share_of=["subcategory"]),
             dict(filters={"tags": ["burn"]}, share_of=["tags"], metrics=["request_count"]),
             dict(filters={"tags": ["burn"]}, group_by="tag", share_of=["tags"], metrics=["request_count"],
                  period={"mode": "preset", "preset": "all_time"}),
             dict(person={"reference": "P001"}, share_of=["person"]),
             dict(group_by="month", show_share=True)]
    for extra in specs:
        spec = QuerySpec.model_validate({"person": None, "metrics": ["paid_aed"], "period": year, **extra})
        pid = None
        got = []
        for postgres in (False, True):
            use(monkeypatch, pg, built, postgres)
            if spec.person:
                pid = people.find_by_reference("P001")[0]["person_id"]
            got.append(compiler.run(spec, pid).rows)
        assert got[0] == got[1] and got[0], extra
    people._directory.clear(), people._indexes.clear()
