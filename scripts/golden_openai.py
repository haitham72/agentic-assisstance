#!/usr/bin/env python3
"""Run the golden questions once on the hosted model (OPENAI_MODEL). PAID: one call per question turn.
Never runs the holdout set. Usage: python scripts/golden_openai.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import bench, limits, llm  # noqa: E402

run_id = bench.start(None, 42, [llm.openai_model()], [0], complete=llm.complete_json_openai)
while bench.RUNS[run_id]["status"] == "running":
    time.sleep(2)
run = bench.RUNS[run_id]
if run["status"] == "error":
    sys.exit(f"bench error: {run.get('error')}")
(combo,) = run["combos"]
print(f"SCORE {combo['passed']}/{combo['total']} wrong_numbers={combo['wrong_numbers']} avg_ms={combo['avg_ms']} "
      f"paid_calls={limits._spent['used']}")
for row in run["results"]:
    if not row["pass"]:
        print(f"FAIL {row['id']} ({row['reason']}) {row['question']}\n  expected: {row['expected_summary'][:300]}\n"
              f"  got: {row['actual_answer'][:400]}")
