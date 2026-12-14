import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_questions import TEST
c = sqlite3.connect(Path(__file__).parent.parent / "data" / "assistance.db")
out = {}
for qid, kind, q, sql in TEST:
    rows = [list(r) for r in c.execute(sql).fetchall()]
    out[qid] = {"kind": "value", "values": rows[0]} if kind == "value" else {"kind": kind, "rows": rows}
    print(qid, "->", rows)
json.dump({"questions": {t[0]: t[2] for t in TEST}, "expected": out}, open(Path(__file__).parent / "test_expected.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
