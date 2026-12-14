"""v2: raw-table library (A) vs views+glossary library (B) vs old compiler. DEV = the 20 questions already seen; TEST = blind T01-T10.
Usage: run_v2.py <model> <out.json>   (sequential; logs ms per question)"""
import json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from app import agent as old, bench
from app.compare import compare
import lc_agent
model, out_path = sys.argv[1], Path(sys.argv[2])
E = Path(__file__).parent
gq = {q["id"]: q["question"] for q in json.load(open(ROOT / "golden/questions.json", encoding="utf-8"))}
gexp = json.load(open(ROOT / "golden/expected.json", encoding="utf-8"))
nx = json.load(open(E / "new_expected.json", encoding="utf-8")); tx = json.load(open(E / "test_expected.json", encoding="utf-8"))
GOLD = ["Q083", "Q071", "Q016", "Q088", "Q049", "Q066", "Q079", "Q069", "Q060", "Q090"]
DEV = [(i, "dev", gq[i], gexp[i]) for i in GOLD] + [(i, "dev", nx["questions"][i], nx["expected"][i]) for i in nx["questions"]]
TEST = [(i, "test", tx["questions"][i], tx["expected"][i]) for i in tx["questions"]]
agents = {"A_raw": lc_agent.build(model, "raw")[0], "B_views": lc_agent.build(model, "views")[0]}
rows = []
def lib(name, q, exp):
    r = lc_agent.ask(agents[name], q, recursion_limit=25)
    if r["rows"] is None:
        return {"pass": False, "why": "no_result" if not r["error"] else "agent_error", **{k: r[k] for k in ("ms", "queries", "error")}, "rows": [], "text": r["text"][:200]}
    ok = compare(exp, r["rows"])[0]
    return {"pass": ok, "why": "ok" if ok else "wrong", "rows": r["rows"][:5], "text": r["text"][:200], **{k: r[k] for k in ("ms", "queries", "error")}}
for qid, src, q, exp in DEV + TEST:
    row = {"id": qid, "set": src, "q": q, "expected": exp}
    if src == "test":                                   # dev results for old + A already exist in results_9b.json / results.json
        old.reset("v2"); t = time.perf_counter(); r = old.ask("v2", q, 0, model); ok, why = bench.judge(exp, r)
        row["old"] = {"pass": ok, "why": why, "status": r.status, "answer": r.answer[:150], "ms": round((time.perf_counter() - t) * 1000)}
        row["A_raw"] = lib("A_raw", q, exp)
    row["B_views"] = lib("B_views", q, exp)
    rows.append(row)
    print(qid, src, "B", "PASS" if row["B_views"]["pass"] else "FAIL", f'{row["B_views"]["ms"]}ms',
          ("| A " + ("PASS" if row["A_raw"]["pass"] else "FAIL") + f' {row["A_raw"]["ms"]}ms | OLD ' + ("PASS" if row["old"]["pass"] else "FAIL")) if src == "test" else "", flush=True)
    json.dump(rows, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
