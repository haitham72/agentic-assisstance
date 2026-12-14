#!/usr/bin/env python3
"""The dataset of questions the app could not answer (or answered wrongly). Local file, never committed.

  failed_queries.py add --question "..." --status unsupported|clarify|wrong|error|vague [--reason "..."] [--spec JSON]
  failed_queries.py list [--state new|packet|proposed|approved|implemented|rejected]
  failed_queries.py show F001
  failed_queries.py set F001 --state approved [--note "..."]

Importable too:  from failed_queries import log_failure   (so app/agent.py can call it later)
Only `question_sanitized` may leave this machine; `question` is the raw text kept for replaying locally.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import FAILED_LOG, sanitize_text  # noqa: E402

STATES = ("new", "packet", "proposed", "approved", "implemented", "rejected")
STATUSES = ("unsupported", "clarify", "wrong", "error", "vague")


def _read():
    if not FAILED_LOG.exists():
        return []
    return [json.loads(l) for l in FAILED_LOG.read_text(encoding="utf-8").splitlines() if l.strip()]


def _write(rows):
    FAILED_LOG.parent.mkdir(parents=True, exist_ok=True)
    FAILED_LOG.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _norm(q):
    return re.sub(r"\s+", " ", q.strip().lower())


def log_failure(question, status, reason="", spec=None):
    """Append a failure, or bump `count` when the same sanitized question is already logged. Returns the entry."""
    assert status in STATUSES, f"status must be one of {STATUSES}"
    rows = _read()
    clean = sanitize_text(question)
    for r in rows:
        if _norm(r["question_sanitized"]) == _norm(clean):
            r["count"] = r.get("count", 1) + 1
            variants = r.setdefault("variants", [])           # raw wordings kept locally for replay / clarification pairs
            if question != r["question"] and question not in variants:
                variants.append(question)
            _write(rows)
            return r
    entry = {"id": f"F{len(rows) + 1:03d}", "ts": datetime.now().isoformat(timespec="seconds"), "count": 1,
             "question": question, "question_sanitized": clean, "status": status, "reason": reason,
             "spec": sanitize_text(json.dumps(spec, ensure_ascii=False)) if spec else None,
             "state": "new", "note": ""}
    rows.append(entry)
    _write(rows)
    return entry


def get(fid):
    for r in _read():
        if r["id"] == fid:
            return r
    raise SystemExit(f"no failed query {fid}")


def set_state(fid, state=None, note=None):
    rows = _read()
    for r in rows:
        if r["id"] == fid:
            if state:
                assert state in STATES, f"state must be one of {STATES}"
                r["state"] = state
            if note:
                r["note"] = (r["note"] + " | " if r["note"] else "") + note
            _write(rows)
            return r
    raise SystemExit(f"no failed query {fid}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--question", required=True)
    a.add_argument("--status", required=True, choices=STATUSES)
    a.add_argument("--reason", default="")
    a.add_argument("--spec")
    l = sub.add_parser("list")
    l.add_argument("--state", choices=STATES)
    s = sub.add_parser("show")
    s.add_argument("id")
    t = sub.add_parser("set")
    t.add_argument("id")
    t.add_argument("--state", choices=STATES)
    t.add_argument("--note")
    args = ap.parse_args()
    if args.cmd == "add":
        e = log_failure(args.question, args.status, args.reason, json.loads(args.spec) if args.spec else None)
        print(f"{e['id']} (seen {e['count']}x): {e['question_sanitized']}")
    elif args.cmd == "list":
        for r in _read():
            if not args.state or r["state"] == args.state:
                print(f"{r['id']} [{r['state']}] {r['status']} x{r['count']}: {r['question_sanitized']}")
    elif args.cmd == "show":
        print(json.dumps(get(args.id), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(set_state(args.id, args.state, args.note), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
