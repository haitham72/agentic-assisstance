"""Benchmark runner: golden questions with expected answers -> pass/fail + markdown report."""
import json
import random
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from app import agent, llm
from app.compare import compare

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "golden"
REPORTS = ROOT / "reports"
RUNS: dict = {}   # run_id -> progress dict
WRONG_NUMBER_REASONS = ("wrong_value", "wrong_rows")   # confident wrong answers; G3 needs 0


def load_questions():
    return json.loads((GOLDEN / "questions.json").read_text(encoding="utf-8"))


def load_expected():
    p = GOLDEN / "expected.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def load_holdout():
    """golden/holdout.json: the held-back reworded questions, written by someone else for the final gate.
    ONLY called when a run is started with the explicit holdout flag (scripts/run_matrix.py --holdout).
    A paraphrase points to its independent oracle entry with paraphrase_of. Inline expected
    entries are also accepted. Never read the real holdout from tests, prompts or tuning scripts."""
    items = json.loads((GOLDEN / "holdout.json").read_text(encoding="utf-8"))
    questions = [{"id": q["id"], "question": q["question"], "follow_up_of": q.get("follow_up_of")} for q in items]
    oracle = load_expected()
    expected = {q["id"]: q["expected"] if "expected" in q else oracle[q["paraphrase_of"]] for q in items}
    return questions, expected


def select(count, seed, questions=None, expected=None):
    """Ids with expected answers: all, or `count` picked with Random(seed). Returns sorted ids."""
    expected = expected if expected is not None else load_expected()
    ids = sorted(i for i in expected)
    if count is not None and count < len(ids):
        ids = sorted(random.Random(seed).sample(ids, count))
    return ids


def plan(ids, questions=None):
    """Sessions to run: each is [prerequisite follow-up chain..., target]. Targets are scored."""
    qs = {q["id"]: q for q in (questions or load_questions())}
    units = []
    for qid in ids:
        chain, cur = [qid], qs[qid].get("follow_up_of")
        while cur:
            chain.insert(0, cur)
            cur = qs[cur].get("follow_up_of")
        units.append(chain)
    return units


def expected_summary(exp):
    if exp["kind"] == "value":
        return ", ".join(str(v) for v in exp["values"])
    if exp["kind"] in ("rows", "rows_unordered", "contains_row"):
        return ("contains: " if exp["kind"] == "contains_row" else "") + "; ".join(" - ".join(str(x) for x in r) for r in exp["rows"]) or "(no rows)"
    return "clarify: " + ", ".join(exp["candidates"])


def judge(exp, res):
    """Return (pass, reason) for an AskResult against an expected entry."""
    if exp["kind"] == "clarify":
        if res.status != "clarify":
            return False, "missed_clarification" if res.status in ("answer", "not_found") else _error_reason(res)
        ok, _ = compare(exp, [c["person_reference"] for c in res.candidates])
        return (ok, "ok" if ok else "wrong_rows")
    if res.status == "clarify":
        return False, "unexpected_clarification"
    if res.status != "answer":
        return False, _error_reason(res)
    ok, _ = compare(exp, res.steps["rows"])
    return (True, "ok") if ok else (False, "wrong_value" if exp["kind"] == "value" else "wrong_rows")


def _error_reason(res):
    if res.status == "unsupported":
        return "unsupported"
    if res.status == "not_found":
        return "wrong_value"
    stage = (res.error or {}).get("stage")
    if stage == "llm":
        return "timeout" if (res.error["message"]).startswith("timeout") else "llm_error"
    return "invalid_spec"


def slug(model):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", (model or "unknown").split("/")[-1])


def _combo_name(started, model, budget, n):
    return f"{started.strftime('%Y-%m-%d_%H%M')}_{slug(model)}_think-{budget}_{n}q.md"


def _run_combo(run_id, combo, units, exp, qs, complete, report_dir, st):
    combo["status"] = "running"
    details = []
    esc = 0
    for n, chain in enumerate(units):
        sid = f"bench-{run_id}-{combo['model']}-{combo['thinking_budget']}-{n}"
        agent.reset(sid)
        for qid in chain:
            t = time.perf_counter()
            res = agent.ask(sid, qs[qid]["question"], combo["thinking_budget"], combo["model"], complete=complete)
            if qid != chain[-1]:
                continue                      # prerequisite: runs for context, not scored
            ms = round((time.perf_counter() - t) * 1000)
            ok, reason = judge(exp[qid], res)
            row = {"model": combo["model"], "thinking_budget": combo["thinking_budget"], "id": qid,
                   "question": qs[qid]["question"], "pass": ok, "reason": reason,
                   "expected_summary": expected_summary(exp[qid]), "actual_answer": res.answer,
                   "ms": ms, "sql_calls": res.sql_calls, "reasoning_tokens": res.reasoning_tokens,
                   "escalated": res.escalated}
            st["results"].append(row)
            details.append((row, res))
            esc += int(res.escalated)
            combo["done"] += 1
            combo["passed"] += int(ok)
            combo["wrong_numbers"] += int(reason in WRONG_NUMBER_REASONS)
            combo["avg_ms"] = round(sum(r["ms"] for r, _ in details) / len(details))
            combo["avg_reasoning_tokens"] = round(sum(r["reasoning_tokens"] for r, _ in details) / len(details), 1)
            combo["thinking_effective"] = res.thinking_effective
    if combo["thinking_budget"] == "adaptive" and details:
        combo["escalation_rate"] = round(esc / len(details), 3)
    path = write_report(st, combo, details, report_dir)
    combo["report_path"] = _rel(path)
    combo["status"] = "done"
    return details


def run_bench(run_id, complete=None, report_dir=None):
    """Run the whole matrix, updating RUNS[run_id]. Normally called from a thread.
    parallel_models: one worker per model (that model's budgets in order), else everything in order."""
    st = RUNS[run_id]
    report_dir = Path(report_dir or REPORTS)
    try:
        if st.get("holdout"):
            questions, exp = load_holdout()
        else:
            questions, exp = load_questions(), load_expected()
        qs = {q["id"]: q for q in questions}
        ids = select(st["count"], st["seed"], expected=exp)      # same questions for every combo
        units = plan(ids, questions)
        for c in st["combos"]:
            c["total"] = len(ids)
        by_combo = {}

        def worker(combos):
            for combo in combos:
                by_combo[id(combo)] = _run_combo(run_id, combo, units, exp, qs, complete, report_dir, st)

        if st["parallel_models"]:
            models = list(dict.fromkeys(c["model"] for c in st["combos"]))
            threads = [threading.Thread(target=worker, args=([c for c in st["combos"] if c["model"] == m],))
                       for m in models]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        else:
            worker(st["combos"])
        done = [(c, by_combo[id(c)]) for c in st["combos"]]
        st["summary_path"] = _rel(write_matrix(st, done, ids, report_dir))
        st["status"] = "done"
    except Exception as e:     # keep the page informed rather than dying silently
        st["status"] = "error"
        st["error"] = f"{type(e).__name__}: {e}"


def _rel(path):
    path = Path(path)
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def start(count, seed, models, budgets, complete=None, report_dir=None, loaded=None, parallel_models=False,
          holdout=False):
    """models=None -> every model loaded right now, read ONCE here (never per question).
    budgets: reasoning-token budgets (ints) and/or "adaptive"."""
    if models is None:
        models = loaded if loaded is not None else llm.loaded_models()[0]
    now = datetime.now()
    run_id = now.strftime("%Y-%m-%dT%H-%M-%S")
    while run_id in RUNS:                       # two starts in the same second
        run_id += "b"
    combos = [{"model": m, "thinking_budget": llm.resolve_thinking(t), "status": "queued", "done": 0, "total": 0,
               "passed": 0, "wrong_numbers": 0, "avg_ms": None, "avg_reasoning_tokens": None,
               "report_path": None} for m in models for t in budgets]
    RUNS[run_id] = {"status": "running", "seed": seed, "count": count, "combos": combos, "results": [],
                    "summary_path": None, "started": now, "parallel_models": parallel_models, "holdout": holdout}
    if not combos:
        RUNS[run_id].update(status="error", error="no models to run (is LM Studio reachable?)")
        return run_id
    threading.Thread(target=run_bench, args=(run_id, complete, report_dir), daemon=True).start()
    return run_id


def public(run_id):
    st = RUNS.get(run_id)
    if st is None:
        return None
    out = {k: st[k] for k in ("status", "seed", "count", "combos", "results", "summary_path")}
    out["parallel_models"] = st["parallel_models"]
    if st.get("error"):
        out["error"] = st["error"]
    return out


def _pct(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(round(p * (len(vals) - 1))))] if vals else 0


def write_report(st, combo, details, report_dir):
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    started, n = st["started"], combo["total"]
    ms = [r["ms"] for r, _ in details]
    contention = " (latency measured under contention: models ran in parallel)" if st["parallel_models"] else ""
    L = [f"# Bench report {slug(combo['model'])} think-{combo['thinking_budget']}", "",
         f"- Model: {combo['model']}",
         f"- Thinking budget: {combo['thinking_budget']}",
         f"- Thinking effective: {combo.get('thinking_effective')}",
         f"- Seed: {st['seed']}",
         f"- Date: {started.strftime('%Y-%m-%d %H:%M')}",
         f"- Score: {combo['passed']}/{n}",
         f"- Wrong numbers: {combo['wrong_numbers']}",
         f"- Average ms: {round(sum(ms) / len(ms)) if ms else 0}{contention}",
         f"- p95 ms: {_pct(ms, 0.95)}",
         f"- Average reasoning tokens: {combo.get('avg_reasoning_tokens')}"]
    if "escalation_rate" in combo:
        L.append(f"- Escalation rate: {combo['escalation_rate']}")
    L += ["", "## Summary", "", "| ID | Pass | Reason | ms | Reasoning tokens | SQL calls |", "|---|---|---|---|---|---|"]
    for r, _ in details:
        L.append(f"| {r['id']} | {'PASS' if r['pass'] else 'FAIL'} | {r['reason']} | {r['ms']} | {r['reasoning_tokens']} | {r['sql_calls']} |")
    L += ["", "## Details"]
    for r, res in details:
        L += ["", f"### {r['id']} {'PASS' if r['pass'] else 'FAIL'} ({r['reason']})", "",
              f"- Question: {r['question']}",
              f"- Expected: {r['expected_summary']}",
              f"- Actual answer: {r['actual_answer']}".replace("\n", "\n  "),
              f"- ms: {r['ms']}, sql_calls: {r['sql_calls']}, repairs: {res.repairs}, reasoning tokens: {r['reasoning_tokens']}, escalated: {r['escalated']}",
              f"- QuerySpec: `{json.dumps(res.steps.get('query_spec'), ensure_ascii=False)}`",
              "- SQL:", "", "```sql", (res.steps.get("sql") or "(none)"), "```",
              f"- Params: `{json.dumps(res.steps.get('params'), ensure_ascii=False)}`"]
        if res.error:
            L.append(f"- Error: {res.error}")
    path = report_dir / _combo_name(started, combo["model"], combo["thinking_budget"], n)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def write_matrix(st, done_combos, ids, report_dir):
    report_dir = Path(report_dir)
    started = st["started"]
    label = lambda c: f"{slug(c['model'])} think-{c['thinking_budget']}"
    L = [f"# Matrix run {started.strftime('%Y-%m-%d %H:%M')}", "",
         f"- Seed: {st['seed']}", f"- Questions: {len(ids)}",
         f"- Parallel models: {st['parallel_models']}" + (" (latency measured under contention)" if st["parallel_models"] else ""), "",
         "## Combinations", "",
         "| Model | Thinking budget | Score | Wrong numbers | Avg ms | p95 ms | Avg reasoning tokens | Escalation rate | Report |",
         "|---|---|---|---|---|---|---|---|---|"]
    for c, details in done_combos:
        ms = [r["ms"] for r, _ in details]
        L.append(f"| {c['model']} | {c['thinking_budget']} | {c['passed']}/{c['total']} | {c['wrong_numbers']} | "
                 f"{c['avg_ms']} | {_pct(ms, 0.95)} | {c.get('avg_reasoning_tokens')} | {c.get('escalation_rate', '-')} | {c['report_path']} |")
    L += ["", "## Per question", "", "| ID | " + " | ".join(label(c) for c, _ in done_combos) + " |",
          "|---|" + "---|" * len(done_combos)]
    for qid in ids:
        cells = []
        for c, details in done_combos:
            r = next((r for r, _ in details if r["id"] == qid), None)
            cells.append("-" if r is None else "PASS" if r["pass"] else f"FAIL ({r['reason']})")
        L.append(f"| {qid} | " + " | ".join(cells) + " |")
    path = report_dir / f"{started.strftime('%Y-%m-%d_%H%M')}_matrix_{len(ids)}q.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def list_reports(report_dir=None):
    out = []
    for p in sorted(Path(report_dir or REPORTS).glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        if p.name == "LOG.md" or "_matrix_" in p.name:
            continue
        text = p.read_text(encoding="utf-8")
        g = lambda k: (re.search(rf"^- {k}: (.*)$", text, re.M) or [None, None])[1]
        budget = g("Thinking budget")
        out.append({"name": p.name, "model": g("Model"),
                    "thinking_budget": int(budget) if budget and budget.isdigit() else budget,
                    "score": g("Score"), "created": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")})
    return out
