"""question -> QuerySpec (one LLM call, at most one repair) -> person -> SQL -> template answer."""
import json
import sys
import time
from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from app import blocks, compiler, dates, llm, people
from app.db import AS_OF
from app.metrics import LABELS, METRICS, unit
from app.prompt import render_prompt, user_message
from app.schema import QuerySpec

MAX_SQL_CALLS = 2
TOP_SHOWN = 10
AS_OF_DATE = date.fromisoformat(AS_OF[:10])
SESSIONS: dict = {}   # session_id -> {"context": {...}|None, "pending": {...}|None}


class AskResult(BaseModel):
    status: str                      # answer | clarify | not_found | unsupported | error
    answer: str = ""
    candidates: list = []
    steps: dict = {}
    sql_calls: int = 0
    repairs: int = 0
    timing_ms: dict = {}
    model: Optional[str] = None
    thinking: str = "instant"        # requested mode name (or the budget, or "adaptive")
    thinking_budget: object = 0      # requested reasoning-token budget (int) or "adaptive"
    reasoning_tokens: int = 0        # reasoning tokens actually used (all LLM calls of this question)
    escalated: bool = False          # adaptive only: retried with the medium budget
    thinking_effective: Optional[bool] = None   # extra: what the model actually did
    error: Optional[dict] = None
    evidence: Optional[dict] = None       # request records behind the answer (None for rankings etc.)
    evidence_calls: int = 0               # separate from sql_calls; not part of the 2-call cap
    block: Optional[dict] = None          # which visual to show, chosen from the spec's shape


def _session(sid):
    return SESSIONS.setdefault(sid, {"context": None, "pending": None})


def reset(session_id):
    SESSIONS.pop(session_id, None)


def _steps(**kw):
    s = dict(query_spec=None, person=None, resolved_period=None, sql=None, params=None,
             columns=None, rows=None, row_count=None, truncated=None)
    s.update(kw)
    return s


def _spec_json(spec):
    return spec.model_dump(mode="json", exclude_defaults=True, exclude_none=True)


class _Run:
    """Per-question bookkeeping: SQL-call cap, timings, LLM calls."""
    def __init__(self, thinking):
        self.t0 = time.perf_counter()
        self.reasoning_tokens = 0
        self.escalated = False
        self.llm_ms = self.db_ms = 0
        self.sql_calls = 0
        self.repairs = 0
        self.thinking = thinking
        self.effective = None
        self.model = None
        self.evidence = None
        self.evidence_calls = 0
        self.block = None

    def sql(self, fn, *a, **k):
        if self.sql_calls >= MAX_SQL_CALLS:
            raise RuntimeError("SQL call cap (2) reached")
        self.sql_calls += 1
        t = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            self.db_ms += round((time.perf_counter() - t) * 1000)

    def result(self, status, answer="", candidates=(), steps=None, error=None):
        return AskResult(status=status, answer=answer, candidates=list(candidates),
                         steps=steps or _steps(), sql_calls=self.sql_calls, repairs=self.repairs,
                         timing_ms={"llm": self.llm_ms, "db": self.db_ms,
                                    "total": round((time.perf_counter() - self.t0) * 1000)},
                         model=self.model, thinking=llm.budget_name(self.thinking), thinking_budget=self.thinking,
                         reasoning_tokens=self.reasoning_tokens, escalated=self.escalated,
                         thinking_effective=self.effective, error=error,
                         evidence=self.evidence, evidence_calls=self.evidence_calls, block=self.block)

    def error(self, stage, message, steps=None):
        return self.result("error", f"Error ({stage}): {message}", steps=steps,
                           error={"stage": stage, "message": message})


# ---------- formatting ----------
def fmt(v, u):
    if v is None:
        return "n/a (no data)"
    if u == "aed":
        return f"AED {v:,.0f}" if float(v).is_integer() else f"AED {v:,.2f}"
    if u == "date":
        return str(v)
    if u == "pct":
        return f"{float(v):g}%"
    if u == "days":
        return f"{float(v):g} days"
    return f"{int(v):,}"


def _period_text(spec, label_full, metrics):
    if all(not METRICS[m].uses_period for m in metrics):
        return f"right now (as of {AS_OF_DATE.isoformat()})"
    return label_full


def render_answer(spec, person, label_full, res):
    who = f"{person['name_en']} ({person['person_reference']})" if person else "Everyone"
    when = _period_text(spec, label_full, spec.metrics)
    rows, cols = res.rows, res.columns
    if spec.mode == "list":
        if not rows:
            return f"{who}: no requests found for {when}."
        head = f"{who}: {len(rows)}{'+' if res.truncated else ''} request(s) for {when}, newest first"
        lines = []
        for r in rows[:TOP_SHOWN]:
            d = dict(zip(cols, r))
            lines.append(f"- {d['reference']} {d['requested_date']} {d['category']}/{d['subcategory']} "
                         f"{d['status']}: requested {fmt(d['requested_amount'], 'aed')}, "
                         f"approved {fmt(d['approved_amount'], 'aed')}, paid {fmt(d['paid_amount'], 'aed')}, "
                         f"refunded {fmt(d['refunded_amount'], 'aed')}")
        more = f"\n(showing {TOP_SHOWN} of {len(rows)}{'+' if res.truncated else ''})" if len(rows) > TOP_SHOWN else ""
        return head + ":\n" + "\n".join(lines) + more
    if spec.mode == "gaps":
        if not rows:
            return f"{who}: no paid grants for {when}."
        lines = [f"- {d}: " + ("first grant in the period" if g is None else f"{g} days after the previous grant")
                 for d, g in rows[:TOP_SHOWN * 5]]
        return f"{who}: paid grants and gaps for {when}:\n" + "\n".join(lines)
    names = [m for m in spec.metrics]
    if spec.compare_to:
        return _render_compare(spec, who, when, res, label_full)
    if spec.group_by == "none":
        parts = [f"{LABELS[m]} = {fmt(v, unit(m))}" for m, v in zip(names, rows[0])]
        return f"{who}: " + "; ".join(parts) + f" for {when}."
    if not rows:
        return f"No matching records for {when}."
    nkeys = len(cols) - len(names)
    lines = []
    for i, r in enumerate(rows[:TOP_SHOWN], 1):
        key = f"{r[1]} ({r[0]})" if spec.group_by == "person" else " ".join(str(k) for k in r[:nkeys])
        vals = "; ".join(f"{LABELS[m]} {fmt(v, unit(m))}" for m, v in zip(names, r[nkeys:]))
        if spec.show_share:
            vals += f"; share of total {r[-1]:g}%"
        lines.append(f"{i}. {key}: {vals}")
    first = LABELS[names[0]]
    tied = " (tied)" if spec.include_top_ties and len(rows) > 1 else ""
    more = f"\n(showing {TOP_SHOWN} of {len(rows)}{'+' if res.truncated else ''})" if len(rows) > TOP_SHOWN else ""
    return f"By {spec.group_by}, {first}, for {when}{tied}:\n" + "\n".join(lines) + more


def _compare_text(m, d):
    u = unit(m)
    pct = "n/a (previous is 0)" if d[f"{m}_pct_change"] is None else f"{d[f'{m}_pct_change']:g}%"
    return (f"{LABELS[m]} {fmt(d[m], u)} vs {fmt(d[f'{m}_previous'], u)} before, "
            f"difference {fmt(d[f'{m}_difference'], u)}, change {pct}")


def _render_compare(spec, who, when, res, label_full):
    pstart, pend, plabel = dates.comparison_window(spec.period, AS_OF_DATE, spec.compare_to)
    head = f"{when} compared with {plabel}"
    if spec.group_by == "none":
        d = dict(zip(res.columns, res.rows[0]))
        return f"{who}: " + "; ".join(_compare_text(m, d) for m in spec.metrics) + f" ({head})."
    if not res.rows:
        return f"No matching records for {head}."
    lines = []
    nkeys = len(res.columns) - 4 * len(spec.metrics)
    for i, r in enumerate(res.rows[:TOP_SHOWN], 1):
        d = dict(zip(res.columns, r))
        key = f"{r[1]} ({r[0]})" if spec.group_by == "person" else " ".join(str(k) for k in r[:nkeys])
        lines.append(f"{i}. {key}: " + "; ".join(_compare_text(m, d) for m in spec.metrics))
    more = f"\n(showing {TOP_SHOWN} of {len(res.rows)})" if len(res.rows) > TOP_SHOWN else ""
    return f"By {spec.group_by} ({head}):\n" + "\n".join(lines) + more


def _json_safe(params):
    return {k: (v if isinstance(v, (str, int, float, bool, type(None))) else str(v)) for k, v in params.items()}


# ---------- core ----------
def _get_spec(run, session_ctx, question, complete):
    """LLM call + at most one repair. Returns (spec, None) or (None, error_result)."""
    messages = [{"role": "system", "content": render_prompt()},
                {"role": "user", "content": user_message(question, session_ctx)}]
    schema = QuerySpec.model_json_schema()
    for attempt in (0, 1):
        try:
            out = complete(messages, schema, run.thinking, run.model)
        except llm.LLMError as e:
            return None, run.error("llm", f"{'timeout: ' if e.kind == 'timeout' else ''}{e}")
        run.llm_ms += out["ms"]
        run.reasoning_tokens += out.get("reasoning_tokens", 0)
        run.effective = out.get("thinking_effective")
        run.model = out.get("model") or run.model
        try:
            return QuerySpec.model_validate_json(out["content"]), None
        except (ValidationError, ValueError) as e:
            msg = str(e)[:600]
            if attempt == 1:
                return None, run.error("validate", msg)
            run.repairs = 1
            messages += [{"role": "assistant", "content": out["content"]},
                         {"role": "user", "content": f"That JSON was invalid: {msg}\n"
                          "Return the corrected QuerySpec JSON only."}]


def _execute(run, spec, person_row, steps):
    """Run the compiled query for a resolved person (or none) and build the final result."""
    start, end, label = dates.resolve(spec.period, AS_OF_DATE)
    steps["resolved_period"] = {"label": label.split(" (")[0],
                                "start": start.isoformat() if start else None,
                                "end_exclusive": end.isoformat() if end else None}
    try:
        res = run.sql(compiler.run, spec, person_row["person_id"] if person_row else None, AS_OF_DATE)
    except Exception as e:
        return run.error("db", f"{type(e).__name__}: {e}", steps)
    steps.update(sql=res.sql_text, params=_json_safe(res.params), columns=res.columns,
                 rows=res.rows, row_count=len(res.rows), truncated=res.truncated)
    person = steps["person"]
    try:                                    # proof: deterministic evidence + block, no LLM, outside the cap
        pid = person_row["person_id"] if person_row else None
        t = time.perf_counter()
        run.evidence = compiler.run_evidence(spec, pid, AS_OF_DATE)
        run.evidence_calls = 0 if run.evidence is None else 1
        run.db_ms += round((time.perf_counter() - t) * 1000)
        run.block = blocks.make_block(spec, res, steps["resolved_period"])
    except Exception as e:
        run.evidence, run.block = None, None
    return run.result("answer", render_answer(spec, person, label, res), steps=steps)


def _remember(sid, spec, person_row):
    _session(sid)["context"] = {"person_reference": person_row["person_reference"] if person_row else None,
                                "name_en": person_row["name_en"] if person_row else None,
                                "query_spec": _spec_json(spec)}


def _who(person):
    """What the user said about the person, with an Emirates ID masked."""
    if hasattr(person, "emirates_id"):
        return people.mask_eid(person.emirates_id)
    return getattr(person, "name", None) or person.reference


def _person_step(p):
    return {"person_reference": p["person_reference"], "name_en": p["name_en"]}


def _public(p):
    return {k: v for k, v in p.items() if k != "person_id"}


def needs_escalation(res):
    """Deterministic checks for the adaptive mode (no LLM): the first, no-thinking answer is suspect."""
    if res.status == "unsupported" or (res.status == "error" and (res.error or {}).get("stage") == "validate"):
        return True
    if res.status == "not_found":
        return True
    return (res.status == "answer" and res.steps.get("query_spec", {}).get("group_by", "none") != "none"
            and res.steps.get("row_count") == 0)


def ask(session_id, question, thinking="instant", model=None, complete=None, provider="local"):
    """`thinking`: mode name, int budget, "adaptive" or the old bool. adaptive = answer with budget 0 and
    retry once with the medium budget only if needs_escalation() flags the first answer."""
    budget = llm.resolve_thinking(thinking)
    if budget != "adaptive":
        return _ask_once(session_id, question, budget, model, complete, provider)
    first = _ask_once(session_id, question, 0, model, complete, provider)
    if not needs_escalation(first):
        first.thinking, first.thinking_budget = "adaptive", "adaptive"
        return first
    second = _ask_once(session_id, question, llm.ADAPTIVE_RETRY_BUDGET, model, complete, provider)
    second.thinking, second.thinking_budget, second.escalated = "adaptive", "adaptive", True
    second.timing_ms = {k: first.timing_ms.get(k, 0) + second.timing_ms.get(k, 0) for k in second.timing_ms}
    second.repairs += first.repairs
    second.reasoning_tokens += first.reasoning_tokens
    return second


def _ask_once(session_id, question, thinking, model, complete, provider):
    """`model` goes straight to LM Studio; nothing here lists or picks models.
    provider "cloud" answers through the Codex CLI on this machine (no model name needed)."""
    if provider == "cloud":
        complete, model = complete or llm.complete_json_cloud, model or llm.CLOUD_MODEL_NAME
    complete = complete or llm.complete_json
    run = _Run(thinking)
    run.model = model
    sess = _session(session_id)
    sess["pending"] = None
    if not model:
        return run.error("llm", "model is required")
    spec, err = _get_spec(run, sess["context"], question, complete)
    if err:
        return err
    steps = _steps(query_spec=_spec_json(spec))
    if spec.mode == "unsupported":      # honest "can't answer yet": no person lookup, no SQL
        return run.result("unsupported", f"I can't answer that yet: {spec.reason}", steps=steps)
    person_row = None
    if spec.person is not None:
        try:
            found = run.sql(people.find_people, spec.person)
        except Exception as e:
            return run.error("person", f"{type(e).__name__}: {e}", steps)
        if not found:
            who = _who(spec.person)
            return run.result("not_found", f"I couldn't find anyone matching '{who}'.", steps=steps)
        if len(found) > 1:
            sess["pending"] = {"spec": spec, "model": model, "thinking": thinking}
            who = _who(spec.person)
            return run.result("clarify", f"I found {len(found)} people matching '{who}'. Which one?",
                              candidates=[_public(p) for p in found], steps=steps)
        person_row = found[0]
        steps["person"] = _person_step(person_row)
    result = _execute(run, spec, person_row, steps)
    if result.status == "answer":
        _remember(session_id, spec, person_row)
    return result


def choose(session_id, person_reference):
    sess = _session(session_id)
    pending = sess.get("pending")
    run = _Run(pending["thinking"] if pending else 0)
    if not pending:
        return run.error("person", "nothing to choose: no pending clarification for this session")
    run.model = pending["model"]
    spec = pending["spec"]
    found = run.sql(people.find_by_reference, person_reference)
    if not found:
        return run.result("not_found", f"I couldn't find anyone with reference '{person_reference}'.",
                          steps=_steps(query_spec=_spec_json(spec)))
    steps = _steps(query_spec=_spec_json(spec), person=_person_step(found[0]))
    result = _execute(run, spec, found[0], steps)
    if result.status == "answer":
        sess["pending"] = None
        _remember(session_id, spec, found[0])
    return result


def _print(r):
    print(f"status: {r.status}  model: {r.model}  thinking: {r.thinking} (effective: {r.thinking_effective})")
    print(f"answer: {r.answer}")
    for k, v in r.steps.items():
        if v is not None:
            print(f"  {k}: {json.dumps(v, ensure_ascii=False, default=str)[:400]}")
    for c in r.candidates:
        print(f"  candidate: {c['person_reference']} {c['name_en']} ({c['occupation']}) AED {c['total_paid_aed']:,}")
    print(f"sql_calls={r.sql_calls} repairs={r.repairs} timing_ms={r.timing_ms}")
    if r.error:
        print(f"error: {r.error}")


if __name__ == "__main__":
    argv = sys.argv[1:]
    think = argv[argv.index("--thinking") + 1] if "--thinking" in argv else ("high" if "--think" in argv else "instant")
    model = argv[argv.index("--model") + 1] if "--model" in argv else None
    words = [a for i, a in enumerate(argv) if a not in ("--think", "--model", "--thinking")
             and not (i > 0 and argv[i - 1] in ("--model", "--thinking"))]
    if not words:
        sys.exit('usage: python -m app.agent "question" [--model NAME] [--thinking instant|medium|high|N|adaptive]')
    if model is None:                      # CLI convenience only: one lookup, first loaded model
        loaded, _ = llm.loaded_models()
        model = loaded[0] if loaded else None
    _print(ask("cli", " ".join(words), think, model))
