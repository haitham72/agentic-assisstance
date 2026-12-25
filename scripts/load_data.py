#!/usr/bin/env python3
"""Build data/assistance.db (SQLite) from the CSVs. Rebuilds from scratch on every run.

Usage: load_data.py [data_dir] [db_path]

Database contract
- Tables: people, budgets (UNIQUE year+category), purchases, refunds, plus a one-row app_config
  holding as_of. IDs are TEXT UUIDs, references are UNIQUE, money is INTEGER whole AED, timestamps
  are Dubai-local TEXT.
- Status: pending, on_hold, approved, paid, rejected, cancelled. A partial approval is the derived flag
  is_partial (0 < approved < requested), not a status. One payment at most per
  request. Positive paid_amount implies paid_at and status 'paid'.
- Invariants (CHECKs on purchases): 0 <= paid <= approved <= requested, requested > 0;
  pending/on_hold/rejected/cancelled have approved = paid = 0; pending and on_hold have no decided_at;
  approved and paid rows have decided_at; decided_by exists exactly when decided_at does; a payment_voucher
  exists exactly when paid_amount > 0; decided_at >= requested_at; paid_at >= decided_at.
- Not enforceable as CHECKs, so enforced by the generator and tests/test_data.py: a refund comes
  after its payment, cumulative refunds never exceed paid_amount, and a purchase's budget matches
  its request year and category.
- Budget allocations are generated for observed years/categories and are not real policy.
- v_exec_assistance: one row per purchase; refunds are aggregated BEFORE the join so no request is
  duplicated. v_exec_people: one row per person (LEFT JOIN, so people with no requests appear with
  zero totals and NULL dates/averages). Category totals use gross paid. first/last grant dates and
  average_grant_amount mean paid grants. Never group by display name: duplicate names must keep
  distinct person ids and references.
- Views read as_of from app_config (never SQLite 'now').
"""
import csv, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import (CheckConstraint, Column, ForeignKey, Index, Integer, MetaData,
                        String, Table, Text, UniqueConstraint, insert)

from app.db import AS_OF, DB_PATH, ROOT, pg_engine, postgres_url, rw_engine, schema_name

STATUSES = "('pending','on_hold','approved','paid','rejected','cancelled')"

md = MetaData()
people = Table("people", md,
    Column("id", Text, primary_key=True),
    Column("reference", Text, nullable=False, unique=True),
    Column("name_en", Text, nullable=False),
    Column("name_ar", Text, nullable=False),
    Column("occupation", Text),
    Column("registered_at", Text, nullable=False),     # YYYY-MM-DD
    Column("notes", Text),
    Column("gender", Text),                         # stored/filterable for questions; never part of a score
    Column("nationality", Text),                    # same
    Column("emirates_id", Text, unique=True),       # fake 784-YYYY-NNNNNNN-C; lookup key, masked in answers
    Column("photo_url", Text),
    CheckConstraint("gender IN ('male','female')"))
budgets = Table("budgets", md,
    Column("id", Text, primary_key=True),
    Column("year", Integer, nullable=False),
    Column("category", Text, nullable=False),
    Column("allocated_amount", Integer, nullable=False),
    UniqueConstraint("year", "category"),
    CheckConstraint("category IN ('cash','medical','office')"),
    CheckConstraint("allocated_amount >= 0"))
purchases = Table("purchases", md,
    Column("id", Text, primary_key=True),
    Column("reference", Text, nullable=False, unique=True),
    Column("person_id", Text, ForeignKey("people.id"), nullable=False),
    Column("budget_id", Text, ForeignKey("budgets.id"), nullable=False),
    Column("category", Text, nullable=False),
    Column("subcategory", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("requested_amount", Integer, nullable=False),
    Column("approved_amount", Integer, nullable=False),
    Column("paid_amount", Integer, nullable=False),
    Column("status", Text, nullable=False),
    Column("requested_at", Text, nullable=False),      # Dubai local, YYYY-MM-DD HH:MM:SS
    Column("decided_at", Text),
    Column("paid_at", Text),
    Column("decision_note", Text),
    Column("has_documents", Integer, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("decided_by", Text),
    Column("payment_voucher", Text),
    Column("story", Text),                          # Phase 2b: case narrative (NULL for now)
    CheckConstraint("category IN ('cash','medical','office')"),
    CheckConstraint(f"status IN {STATUSES}"),
    CheckConstraint("requested_amount > 0"),
    CheckConstraint("0 <= paid_amount AND paid_amount <= approved_amount "
                    "AND approved_amount <= requested_amount", name="ck_amounts"),
    CheckConstraint("status NOT IN ('pending','on_hold','rejected','cancelled') "
                    "OR (paid_amount = 0 AND approved_amount = 0)", name="ck_unpaid_status"),
    CheckConstraint("status NOT IN ('pending','on_hold') OR decided_at IS NULL", name="ck_pending_no_decision"),
    CheckConstraint("status NOT IN ('approved','paid') "
                    "OR (decided_at IS NOT NULL AND approved_amount > 0)", name="ck_approved"),
    CheckConstraint("(status = 'paid') = (paid_amount > 0)", name="ck_paid_status"),
    CheckConstraint("paid_amount = 0 OR paid_at IS NOT NULL", name="ck_paid_at"),
    CheckConstraint("paid_at IS NULL OR paid_amount > 0", name="ck_paid_at_amount"),
    CheckConstraint("decided_at IS NULL OR decided_at >= requested_at", name="ck_decided_order"),
    CheckConstraint("paid_at IS NULL OR (decided_at IS NOT NULL AND paid_at >= decided_at)",
                    name="ck_paid_order"),
    CheckConstraint("has_documents IN (0,1)"),
    CheckConstraint("(decided_at IS NULL) = (decided_by IS NULL)", name="ck_decided_by"),
    CheckConstraint("(paid_amount > 0) = (payment_voucher IS NOT NULL)", name="ck_voucher"),
    Index("ix_purchases_person_requested", "person_id", "requested_at"),
    Index("ix_purchases_person_paid", "person_id", "paid_at"),
    Index("ix_purchases_person_decided", "person_id", "decided_at"),
    Index("ix_purchases_category_paid", "category", "paid_at"),
    Index("ix_purchases_status", "status"))
person_profiles = Table("person_profiles", md,      # household profile per person (ground truth, synthetic)
    Column("person_id", Text, ForeignKey("people.id"), primary_key=True),
    Column("profile_json", Text, nullable=False))
case_truth = Table("case_truth", md,                # ground-truth CaseProfile v1 per request; severity/missing_info from Python rules
    Column("request_id", Text, ForeignKey("purchases.id"), primary_key=True),
    Column("severity", Integer, nullable=False),
    Column("severity_reasons_json", Text, nullable=False),
    Column("missing_info_json", Text, nullable=False),
    Column("profile_json", Text, nullable=False),
    CheckConstraint("severity BETWEEN 1 AND 5"))
request_tags = Table("request_tags", md,            # controlled vocabulary, derived from the truth profile
    Column("request_id", Text, ForeignKey("purchases.id"), nullable=False),
    Column("tag", Text, nullable=False),
    UniqueConstraint("request_id", "tag"),
    Index("ix_request_tags_tag", "tag"))
attachments = Table("attachments", md,
    Column("id", Text, primary_key=True),
    Column("request_id", Text, ForeignKey("purchases.id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("path", Text, nullable=False),
    Column("caption", Text),
    Index("ix_attachments_request", "request_id"))
refunds = Table("refunds", md,
    Column("id", Text, primary_key=True),
    Column("purchase_id", Text, ForeignKey("purchases.id"), nullable=False),
    Column("amount", Integer, nullable=False),
    Column("reason", Text),
    Column("refunded_at", Text, nullable=False),
    CheckConstraint("amount > 0"),
    Index("ix_refunds_purchase", "purchase_id"))
app_config = Table("app_config", md,
    Column("id", Integer, primary_key=True),
    Column("as_of", Text, nullable=False),
    CheckConstraint("id = 1"))

# The same views serve SQLite and Postgres; only date arithmetic differs.
_SQLITE_DATES = {
    "days_since_request": "CAST(julianday(cfg.as_of_date) - julianday(substr(p.requested_at, 1, 10)) AS INTEGER)",
    "days_since_last": "CAST(julianday(cfg.as_of_date) - julianday(g.last_request_date) AS INTEGER)",
    "d30": "date(as_of, '-29 days')", "m12": "date(as_of, '-12 months', '+1 day')",
    "m24": "date(as_of, '-24 months', '+1 day')"}
_PG_DAY = "to_char(CAST(substr(as_of, 1, 10) AS DATE) {}, 'YYYY-MM-DD')"
_PG_DATES = {
    "days_since_request": "CAST(cfg.as_of_date AS DATE) - CAST(substr(p.requested_at, 1, 10) AS DATE)",
    "days_since_last": "CAST(cfg.as_of_date AS DATE) - CAST(g.last_request_date AS DATE)",
    "d30": _PG_DAY.format("- 29"), "m12": _PG_DAY.format("- INTERVAL '12 months' + INTERVAL '1 day'"),
    "m24": _PG_DAY.format("- INTERVAL '24 months' + INTERVAL '1 day'")}

# Date helpers used below: dates are 'YYYY-MM-DD' text, months 'YYYY-MM', years integers.
VIEW_ASSISTANCE = """
CREATE VIEW v_exec_assistance AS
WITH cfg AS (SELECT as_of, substr(as_of, 1, 10) AS as_of_date FROM app_config),
refunds_by_purchase AS (            -- aggregate BEFORE joining: one row per purchase
    SELECT purchase_id, SUM(amount) AS refunded
    FROM refunds WHERE refunded_at <= (SELECT as_of FROM cfg)
    GROUP BY purchase_id)
SELECT
    p.id AS assistance_id, p.reference, p.person_id,
    pe.reference AS person_reference, pe.name_en, pe.name_ar, pe.gender, pe.nationality, pe.photo_url,
    p.category, p.subcategory, p.description, p.status, p.has_documents,
    p.requested_amount, p.approved_amount, p.paid_amount,
    COALESCE(r.refunded, 0) AS refunded_amount,
    p.paid_amount - COALESCE(r.refunded, 0) AS net_paid_amount,
    substr(p.requested_at, 1, 10) AS requested_date,
    substr(p.decided_at, 1, 10) AS decided_date,
    substr(p.paid_at, 1, 10) AS paid_date,
    substr(p.requested_at, 1, 7) AS request_month,
    CAST(substr(p.requested_at, 1, 4) AS INTEGER) AS request_year,
    substr(p.decided_at, 1, 7) AS approval_month,
    CAST(substr(p.decided_at, 1, 4) AS INTEGER) AS approval_year,
    substr(p.paid_at, 1, 7) AS paid_month,
    CAST(substr(p.paid_at, 1, 4) AS INTEGER) AS paid_year,
    CASE WHEN p.approved_amount > 0 AND p.decided_at IS NOT NULL
         AND p.status IN ('approved','paid') THEN 1 ELSE 0 END AS is_granted,
    CASE WHEN p.paid_amount > 0 AND p.paid_at IS NOT NULL THEN 1 ELSE 0 END AS is_paid,
    cfg.as_of_date AS as_of_date,
    {days_since_request} AS days_since_request,
    CASE WHEN p.approved_amount > 0 AND p.decided_at IS NOT NULL
         AND p.status IN ('approved','paid')
         THEN p.approved_amount - p.paid_amount ELSE 0 END AS approved_unpaid_amount,
    CASE WHEN p.approved_amount > 0 AND p.approved_amount < p.requested_amount THEN 1 ELSE 0 END AS is_partial,
    p.created_by, p.decided_by, p.payment_voucher, p.story,
    (SELECT COUNT(*) FROM attachments at WHERE at.request_id = p.id) AS attachments_count
FROM purchases p
JOIN people pe ON pe.id = p.person_id
CROSS JOIN cfg
LEFT JOIN refunds_by_purchase r ON r.purchase_id = p.id
"""

VIEW_PEOPLE = """
CREATE VIEW v_exec_people AS
WITH cfg AS (
    SELECT substr(as_of, 1, 10) AS as_of_date,
           {d30}              AS d30_start,   -- last 30 days incl. as_of day
           {m12}  AS m12_start,
           {m24}  AS m24_start
    FROM app_config),
agg AS (
    SELECT a.person_id,
        COUNT(*) AS total_requests,
        SUM(a.is_granted) AS total_grants,
        SUM(a.is_paid) AS total_paid_grants,
        SUM(a.requested_amount) AS total_requested_aed,
        SUM(CASE WHEN a.is_granted = 1 THEN a.approved_amount ELSE 0 END) AS total_approved_aed,
        SUM(a.paid_amount) AS total_paid_aed,
        SUM(a.refunded_amount) AS total_refunded_aed,
        SUM(a.net_paid_amount) AS net_assistance_aed,
        SUM(a.paid_amount) FILTER (WHERE a.category = 'cash') AS cash_assistance_aed,
        SUM(a.paid_amount) FILTER (WHERE a.category = 'medical') AS medical_assistance_aed,
        SUM(a.paid_amount) FILTER (WHERE a.category = 'office') AS office_assistance_aed,
        COUNT(*) FILTER (WHERE a.status = 'pending') AS pending_requests,
        COUNT(*) FILTER (WHERE a.status = 'on_hold') AS on_hold_requests,
        COUNT(*) FILTER (WHERE a.status = 'rejected') AS rejected_requests,
        COUNT(*) FILTER (WHERE a.requested_date >= cfg.d30_start) AS requests_last_30_days,
        COUNT(*) FILTER (WHERE a.requested_date >= cfg.m12_start) AS requests_last_12_months,
        SUM(a.paid_amount) FILTER (WHERE a.paid_date >= cfg.m12_start) AS assistance_last_12_months,
        SUM(a.paid_amount) FILTER (WHERE a.paid_date >= cfg.m24_start
                                   AND a.paid_date < cfg.m12_start) AS assistance_previous_12_months,
        MIN(a.requested_date) AS first_request_date,
        MAX(a.requested_date) AS last_request_date,
        MIN(a.paid_date) FILTER (WHERE a.is_paid = 1) AS first_grant_date,
        MAX(a.paid_date) FILTER (WHERE a.is_paid = 1) AS last_grant_date,
        AVG(a.paid_amount) FILTER (WHERE a.is_paid = 1) AS average_grant_amount
    FROM v_exec_assistance a CROSS JOIN cfg
    GROUP BY a.person_id)
SELECT
    pe.id AS person_id, pe.reference AS person_reference, pe.name_en, pe.name_ar,
    pe.occupation, pe.registered_at, pe.gender, pe.nationality, pe.emirates_id, pe.photo_url,
    COALESCE(g.total_requests, 0) AS total_requests,
    COALESCE(g.total_grants, 0) AS total_grants,
    COALESCE(g.total_paid_grants, 0) AS total_paid_grants,
    COALESCE(g.total_requested_aed, 0) AS total_requested_aed,
    COALESCE(g.total_approved_aed, 0) AS total_approved_aed,
    COALESCE(g.total_paid_aed, 0) AS total_paid_aed,
    COALESCE(g.total_refunded_aed, 0) AS total_refunded_aed,
    COALESCE(g.net_assistance_aed, 0) AS net_assistance_aed,
    COALESCE(g.cash_assistance_aed, 0) AS cash_assistance_aed,
    COALESCE(g.medical_assistance_aed, 0) AS medical_assistance_aed,
    COALESCE(g.office_assistance_aed, 0) AS office_assistance_aed,
    COALESCE(g.pending_requests, 0) AS pending_requests,
    COALESCE(g.on_hold_requests, 0) AS on_hold_requests,
    COALESCE(g.rejected_requests, 0) AS rejected_requests,
    COALESCE(g.requests_last_30_days, 0) AS requests_last_30_days,
    COALESCE(g.requests_last_12_months, 0) AS requests_last_12_months,
    COALESCE(g.assistance_last_12_months, 0) AS assistance_last_12_months,
    COALESCE(g.assistance_previous_12_months, 0) AS assistance_previous_12_months,
    g.first_request_date, g.last_request_date, g.first_grant_date, g.last_grant_date,
    ROUND(g.average_grant_amount, 2) AS average_grant_amount,
    {days_since_last} AS days_since_last_request
FROM people pe
CROSS JOIN cfg
LEFT JOIN agg g ON g.person_id = pe.id
"""


def _read(path, convert):
    with open(path, newline="", encoding="utf-8") as f:
        return [convert(r) for r in csv.DictReader(f)]


def _none(v):
    return v if v != "" else None


def _read_optional(path, convert):
    return _read(path, convert) if Path(path).exists() else []


def long_stories(seed_dir=None):
    """seed/long_stories.jsonl ({brief_id, request_id, lang, text}) when present: request_id -> text."""
    p = Path(seed_dir or ROOT / "seed") / "long_stories.jsonl"
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            j = json.loads(line)
            out[j["request_id"]] = j["text"]
    return out


def _table_rows(data_dir, seed_dir):
    """CSV files -> [(table, rows)] in foreign-key order."""
    people_rows = _read(data_dir / "people.csv", lambda r: {**r, "photo_url": _none(r["photo_url"])})
    budget_rows = _read(data_dir / "budgets.csv",
                        lambda r: {**r, "year": int(r["year"]),
                                   "allocated_amount": int(r["allocated_amount"])})
    person_id = {r["reference"]: r["id"] for r in people_rows}
    purchase_rows = _read(data_dir / "purchases.csv", lambda r: {
        "id": r["id"], "reference": r["reference"], "person_id": person_id[r["person_reference"]],
        "budget_id": r["budget_id"], "category": r["category"], "subcategory": r["subcategory"],
        "description": r["description"], "requested_amount": int(r["requested_amount"]),
        "approved_amount": int(r["approved_amount"]), "paid_amount": int(r["paid_amount"]),
        "status": r["status"], "requested_at": r["requested_at"],
        "decided_at": _none(r["decided_at"]), "paid_at": _none(r["paid_at"]),
        "decision_note": _none(r["decision_note"]), "has_documents": int(r["has_documents"]),
        "created_by": r["created_by"], "decided_by": _none(r["decided_by"]),
        "payment_voucher": _none(r["payment_voucher"]), "story": _none(r["story"])})
    purchase_id = {r["reference"]: r["id"] for r in purchase_rows}
    refund_rows = _read(data_dir / "refunds.csv", lambda r: {
        "id": r["id"], "purchase_id": purchase_id[r["purchase_reference"]],
        "amount": int(r["amount"]), "reason": r["reason"], "refunded_at": r["refunded_at"]})

    stories = long_stories(seed_dir)
    for r in purchase_rows:
        if r["id"] in stories:
            r["story"] = stories[r["id"]]
    extra = {
        "person_profiles": _read_optional(data_dir / "person_profiles.csv", lambda r: {
            "person_id": person_id[r["person_reference"]], "profile_json": r["profile_json"]}),
        "case_truth": _read_optional(data_dir / "case_truth.csv", lambda r: {
            "request_id": purchase_id[r["purchase_reference"]], "severity": int(r["severity"]),
            "severity_reasons_json": r["severity_reasons_json"], "missing_info_json": r["missing_info_json"],
            "profile_json": r["profile_json"]}),
        "request_tags": _read_optional(data_dir / "request_tags.csv", lambda r: {
            "request_id": purchase_id[r["purchase_reference"]], "tag": r["tag"]}),
        "attachments": _read_optional(data_dir / "attachments.csv", lambda r: {
            "id": r["id"], "request_id": purchase_id[r["purchase_reference"]], "kind": r["kind"], "path": r["path"],
            "caption": r["caption"]}),
    }
    return [(app_config, [{"id": 1, "as_of": AS_OF}]), (people, people_rows), (budgets, budget_rows),
            (purchases, purchase_rows), (refunds, refund_rows), (person_profiles, extra["person_profiles"]),
            (case_truth, extra["case_truth"]), (request_tags, extra["request_tags"]),
            (attachments, extra["attachments"])]


def _fill(conn, tables, rows, dates):
    for tbl, batch in rows:
        if batch:
            conn.execute(insert(tables[tbl.name]), batch)
    conn.exec_driver_sql(VIEW_ASSISTANCE.format(**dates))
    conn.exec_driver_sql(VIEW_PEOPLE.format(**dates))


def _counts(rows):
    n = {tbl.name: len(batch) for tbl, batch in rows}
    return n["people"], n["purchases"], n["refunds"]


def load(data_dir=None, db_path=DB_PATH, seed_dir=None):
    data_dir = Path(data_dir) if data_dir else ROOT / "data"
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-journal", "-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    rows = _table_rows(data_dir, seed_dir)
    eng = rw_engine(db_path)
    with eng.begin() as conn:
        md.create_all(conn)
        _fill(conn, md.tables, rows, _SQLITE_DATES)
    eng.dispose()
    return _counts(rows)


def load_postgres(url, data_dir=None, seed_dir=None, if_missing=False):
    """(Re)build this app's tables and views inside DB_SCHEMA, in one transaction. Only the objects named here
    are dropped, by qualified name and without CASCADE, so nothing outside the schema can be touched.
    Returns None when if_missing and the data is already there."""
    schema = schema_name()
    pg = MetaData()
    for t in md.sorted_tables:
        copy = t.to_metadata(pg)
        for c in copy.columns:
            if isinstance(c.type, Text):
                c.type = Text(collation="C")      # the same ordering and comparisons as SQLite
    eng = pg_engine(url, read_only=False)
    try:
        with eng.begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('people_assistance_load'))")
            if if_missing and conn.exec_driver_sql(f"SELECT to_regclass('{schema}.app_config')").scalar():
                return None
            rows = _table_rows(Path(data_dir) if data_dir else ROOT / "data", seed_dir)
            if not conn.exec_driver_sql(f"SELECT to_regnamespace('{schema}')").scalar():
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            for view in ("v_exec_people", "v_exec_assistance"):
                conn.exec_driver_sql(f'DROP VIEW IF EXISTS "{schema}"."{view}"')
            for t in reversed(pg.sorted_tables):
                conn.exec_driver_sql(f'DROP TABLE IF EXISTS "{schema}"."{t.name}"')
            pg.create_all(conn)
            _fill(conn, pg.tables, rows, _PG_DATES)
    finally:
        eng.dispose()
    return _counts(rows)


if __name__ == "__main__":
    # load_data.py [data_dir] [db_path]            SQLite (local)
    # load_data.py --postgres [--if-missing]       HOSTED=1 and DATABASE_URL; without --if-missing this is the reset
    args = sys.argv[1:]
    if "--postgres" in args:
        url = postgres_url()
        if not url:
            sys.exit("HOSTED=1 and DATABASE_URL are required")
        n = load_postgres(url, if_missing="--if-missing" in args)
        if n is None:
            print(f"schema {schema_name()} is already loaded")
            sys.exit(0)
    else:
        n = load(*args[:2])
    print(f"loaded people={n[0]} purchases={n[1]} refunds={n[2]}")
