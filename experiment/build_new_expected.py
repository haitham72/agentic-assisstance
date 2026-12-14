import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from new_questions import NEW
c = sqlite3.connect(Path(__file__).parent.parent / "data" / "assistance.db")
out = {}
for qid, kind, q, sql in NEW:
    rows = [list(r) for r in c.execute(sql).fetchall()]
    out[qid] = {"kind": kind, "values": rows[0]} if kind == "value" else {"kind": "rows", "rows": rows}
    print(qid, q[:70], "->", rows)
json.dump({"questions": {n[0]: n[2] for n in NEW}, "expected": out}, open(Path(__file__).parent / "new_expected.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
