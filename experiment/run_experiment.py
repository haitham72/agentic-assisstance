"""Sequential A/B: old pipeline (app.agent, compiler) vs LangChain SQLDatabaseToolkit, same questions, same model,
same row-level grader (app.compare). Usage: run_experiment.py [think_budget_for_old=0] [lc_effort=none] [out.json]"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from app import agent as old, bench
from app.compare import compare
import lc_agent

import os
MODEL = os.environ.get("EXP_MODEL", "qwen3.5-4b")
GOLD = ["Q083", "Q071", "Q016", "Q088", "Q049", "Q066", "Q079", "Q069", "Q060", "Q090"]
gq = {q["id"]: q["question"] for q in json.load(open(ROOT / "golden/questions.json", encoding="utf-8"))}
gexp = json.load(open(ROOT / "golden/expected.json", encoding="utf-8"))
nx = json.load(open(Path(__file__).parent / "new_expected.json", encoding="utf-8"))
SET = [(i, "golden", gq[i], gexp[i]) for i in GOLD] + [(i, "new", nx["questions"][i], nx["expected"][i]) for i in nx["questions"]]

old_budget = int(sys.argv[1]) if len(sys.argv) > 1 else 0
effort = (sys.argv[2] if len(sys.argv) > 2 else "none")
out_path = Path(sys.argv[3] if len(sys.argv) > 3 else Path(__file__).parent / "results.json")
agent, _ = lc_agent.build(MODEL, think_effort=None if effort == "default" else effort)
results = []
for qid, src, q, exp in SET:
    old.reset("exp")
    t = time.perf_counter()
    r = old.ask("exp", q, old_budget, MODEL)
    ok, why = bench.judge(exp, r)
    o = {"pass": ok, "why": why, "status": r.status, "answer": r.answer[:200], "ms": round((time.perf_counter() - t) * 1000), "sql": r.sql_calls}
    lc = lc_agent.ask(agent, q)
    if lc["rows"] is None:
        lok, lwhy = False, "no_query_result" if not lc["error"] else "agent_error"
    else:
        lok, lwhy = compare(exp, lc["rows"]); lwhy = "ok" if lok else "wrong"
    row = {"id": qid, "src": src, "q": q, "expected": exp, "old": o,
           "lib": {"pass": lok, "why": lwhy, "rows": (lc["rows"] or [])[:5], "text": lc["text"][:200], "error": lc["error"],
                   "ms": lc["ms"], "queries": lc["queries"], "tool_calls": lc["tool_calls"]}}
    results.append(row)
    print(f"{qid} {src:6} OLD {'PASS' if ok else 'FAIL'}({why}) {o['ms']}ms | LIB {'PASS' if lok else 'FAIL'}({lwhy}) {lc['ms']}ms q={lc['queries']}", flush=True)
    json.dump(results, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
for src in ("golden", "new"):
    s = [r for r in results if r["src"] == src]
    print(f"{src}: OLD {sum(r['old']['pass'] for r in s)}/{len(s)}  LIB {sum(r['lib']['pass'] for r in s)}/{len(s)}")
