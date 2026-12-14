#!/usr/bin/env python3
"""Build the sanitized packet a cloud model may see for one failed question.

  sample_packet.py F001 [--seed 7] [--rows 3]  ->  reports/proposals/F001/packet.md

Contents: the sanitized question and how the app failed, what the app can express today (QuerySpec schema + metric
registry), the data columns, and N random sample rows per table with every identifying column replaced by a placeholder.
Only columns on the SAFE allowlist are ever shown; anything else (names, ids, free text, vouchers, ...) is `<column>`.
The packet is sanitized as a whole and must pass leak_check() or nothing is written (exit code 2).
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import PROPOSALS, appdb, leak_check, sanitize_text, sensitive_terms  # noqa: E402
import failed_queries as fq  # noqa: E402
from app.metrics import METRICS  # noqa: E402
from app.schema import QuerySpec  # noqa: E402

SAFE = {   # table/view -> columns that carry no identity. Default for everything else: redacted.
    "v_exec_assistance": {
        "category", "subcategory", "status", "has_documents", "requested_amount", "approved_amount", "paid_amount",
        "refunded_amount", "net_paid_amount", "requested_date", "decided_date", "paid_date", "request_month",
        "request_year", "approval_month", "approval_year", "paid_month", "paid_year", "is_granted", "is_paid",
        "as_of_date", "days_since_request", "approved_unpaid_amount", "is_partial", "attachments_count"},
    "v_exec_people": {
        "total_requests", "total_grants", "total_paid_grants", "total_requested_aed", "total_approved_aed",
        "total_paid_aed", "total_refunded_aed", "net_assistance_aed", "cash_assistance_aed", "medical_assistance_aed",
        "office_assistance_aed", "pending_requests", "on_hold_requests", "rejected_requests", "requests_last_30_days",
        "requests_last_12_months", "assistance_last_12_months", "assistance_previous_12_months", "first_request_date",
        "last_request_date", "first_grant_date", "last_grant_date", "average_grant_amount", "days_since_last_request"},
    "refunds": {"amount", "refunded_at"},
    "request_tags": {"tag"},
    "budgets": {"year", "category", "allocated_amount"},
}


def sample_table(conn, table, n, rng):
    cur = conn.execute(f"SELECT * FROM {table}")          # `table` comes from the SAFE allowlist above, never from input
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    picked = rng.sample(rows, min(n, len(rows)))
    shown = [[(v if c in SAFE[table] else f"<{c}>") for c, v in zip(cols, r)] for r in picked]
    return cols, shown, len(rows)


def md_table(cols, rows):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def build(entry, seed, n):
    rng = random.Random(seed)
    conn = appdb.ro_connect()
    try:
        parts = [f"# Packet for {entry['id']}  (sample seed {seed}, {n} rows per table)",
                 "## Failed question (sanitized)", entry["question_sanitized"],
                 "## How the app failed", f"status: {entry['status']}\nreason: {entry['reason'] or '(none)'}\n"
                 f"seen {entry.get('count', 1)} time(s)"
                 + (f"\nspec the local model produced: {entry['spec']}" if entry.get("spec") else ""),
                 "## What the app can express today: the QuerySpec JSON schema",
                 "The local model fills this form; a compiler turns it into SQL. It never writes SQL.",
                 "```json\n" + json.dumps(QuerySpec.model_json_schema(), separators=(",", ":")) + "\n```",
                 "## Metric registry (each metric = aggregate kind + optional base filter + the date column its period applies to)"]
        parts.append(md_table(["name", "kind", "date", "value", "uses_period", "description"],
                              [[m.name, m.kind, m.date, m.value, m.uses_period, m.description] for m in METRICS.values()]))
        parts.append("## Data columns of v_exec_assistance (one row per request; every metric runs over this view)")
        info = conn.execute("PRAGMA table_info(v_exec_assistance)").fetchall()
        parts.append(", ".join(f"{r[1]} {r[2]}" for r in info))
        parts.append(f"## Sample rows: {n} random rows per table. Identifying columns appear as <column>; rows are "
                     "independent, so ids do not line up across tables.")
        for table in SAFE:
            try:
                cols, rows, total = sample_table(conn, table, n, rng)
            except Exception as e:                      # a table missing in this build: say so, do not fail the packet
                parts.append(f"### {table}\n(unavailable: {type(e).__name__})")
                continue
            parts.append(f"### {table} ({total} rows)\n" + md_table(cols, rows))
    finally:
        conn.close()
    return sanitize_text("\n\n".join(parts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--rows", type=int, default=3)
    args = ap.parse_args()
    entry = fq.get(args.id)
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(10**6)
    text = build(entry, seed, args.rows)
    leaks = leak_check(text, sensitive_terms())
    if leaks:
        print(f"LEAK CHECK FAILED, packet not written. Still present: {leaks}", file=sys.stderr)
        sys.exit(2)
    out = PROPOSALS / args.id
    out.mkdir(parents=True, exist_ok=True)
    (out / "packet.md").write_text(text, encoding="utf-8")
    fq.set_state(args.id, "packet")
    print(f"packet written: {out / 'packet.md'}  ({len(text)} chars, leak check clean, seed {seed})")


if __name__ == "__main__":
    main()
