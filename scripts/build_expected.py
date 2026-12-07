#!/usr/bin/env python3
"""Run golden/oracle.sql against the base tables and write golden/expected.json.

Usage: build_expected.py [db_path] [oracle_sql] [out_json]
Expected format per question:
  {"kind": "value",   "values": [...]}
  {"kind": "rows",    "rows": [[...], ...]}
  {"kind": "rows_unordered", "rows": [[...], ...]}
  {"kind": "contains_row", "rows": [[...], ...]}   (each row must appear among the actual rows)
  {"kind": "clarify", "candidates": ["P005", "P006"]}
"""
import json, re, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse(sql_text):
    """Split the oracle file on '-- Qnnn kind' header lines -> [(qid, kind, sql)]."""
    parts = re.split(r"^-- (Q\d{3}) (value|rows|rows_unordered|contains_row|clarify)\s*$", sql_text, flags=re.M)
    return [(parts[i], parts[i + 1], parts[i + 2].strip()) for i in range(1, len(parts), 3)]


def build(db_path=ROOT / "data" / "assistance.db", oracle=ROOT / "golden" / "oracle.sql"):
    conn = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    expected = {}
    for qid, kind, sql in parse(Path(oracle).read_text(encoding="utf-8")):
        rows = [list(r) for r in conn.execute(sql).fetchall()]
        if kind == "value":
            assert len(rows) == 1, f"{qid}: expected one row"
            expected[qid] = {"kind": "value", "values": rows[0]}
        elif kind in ("rows", "rows_unordered", "contains_row"):
            expected[qid] = {"kind": kind, "rows": rows}
        else:
            expected[qid] = {"kind": "clarify", "candidates": [r[0] for r in rows]}
    conn.close()
    return expected


if __name__ == "__main__":
    a = sys.argv[1:]
    out = Path(a[2]) if len(a) > 2 else ROOT / "golden" / "expected.json"
    exp = build(*a[:2])
    out.write_text(json.dumps(exp, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(exp)} questions)")
