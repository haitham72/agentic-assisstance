#!/usr/bin/env python3
"""Run the bench matrix in-process and print the matrix summary.

Usage: run_matrix.py [count|all] [seed] [budgets e.g. 0,200,500,adaptive] [parallel] [--holdout]
--holdout runs golden/holdout.json instead of the golden set (final gate only; never tune against it).
Reads the loaded LM Studio models once, runs every model x thinking on the same seeded questions.
"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import bench

holdout = "--holdout" in sys.argv
sys.argv = [a for a in sys.argv if a != "--holdout"]
count = None if len(sys.argv) < 2 or sys.argv[1] == "all" else int(sys.argv[1])
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 42
budgets = [x if x == "adaptive" else int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "0").split(",")]
parallel = len(sys.argv) > 4 and sys.argv[4] == "parallel"
rid = bench.start(count, seed, None, budgets, parallel_models=parallel, holdout=holdout)
while bench.RUNS[rid]["status"] == "running":
    time.sleep(2)
st = bench.RUNS[rid]
if st["status"] == "error":
    sys.exit(f"bench error: {st.get('error')}")
print(Path(bench.ROOT / st["summary_path"]).read_text(encoding="utf-8"))
