"""question -> QuerySpec (one LLM call, at most one repair) -> person -> SQL -> template answer."""
import json
import re
import sys
import time
from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from app import blocks, compiler, dates, llm, people, suggestions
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
    suggestions: list = []                # 2-3 follow-up chips [{"label", "question"}], built by Python
    spoken_summary: str = ""              # concise TTS summary (never reads long tables/lists/IDs)
    llm: str = "local"                    # which LLM answered: local (LM Studio Qwen) | cloud (Codex CLI)
    fallback: Optional[str] = None        # "local" when a cloud call failed or timed out and local answered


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
        self.suggestions = []
        self.spoken_summary = ""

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
                         evidence=self.evidence, evidence_calls=self.evidence_calls, block=self.block,
                         suggestions=self.suggestions, spoken_summary=self.spoken_summary)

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


def _is_all_time(spec):
    return spec.period.mode == "preset" and spec.period.preset == "all_time"


def _when_clause(spec, label_full, metrics):
    if metrics and all(not METRICS[m].uses_period for m in metrics):
        return f" for right now (as of {AS_OF_DATE.isoformat()})"
    if _is_all_time(spec):
        return ""
    return f" for {label_full}"


def _filter_summary(spec):
    f = spec.filters
    parts = [getattr(f, k) for k in ("gender", "nationality", "category", "subcategory", "status") if getattr(f, k)]
    parts += list(f.tags)
    return ", ".join(p.replace("_", " ") for p in parts)


def _metric_phrase(m, v):
    u = unit(m)
    if v is None:
        return f"{LABELS[m]}: n/a (no data)"
    if u in ("count", "aed"):
        return f"{fmt(v, u)} {LABELS[m]}"
    return f"{LABELS[m]}: {fmt(v, u)}"


def render_answer(spec, person, label_full, res):
    who = f"{person['name_en']} ({person['person_reference']})" if person else None
    prefix = f"{who}: " if who else ""
    flt = _filter_summary(spec)
    flt_txt = f" ({flt})" if flt else ""
    rows, cols = res.rows, res.columns
    if spec.mode == "list":
        when_txt = "" if _is_all_time(spec) else f" for {label_full}"
        if not rows:
            return f"{prefix}no requests found{flt_txt}{when_txt}."
        head = f"{prefix}{len(rows)}{'+' if res.truncated else ''} request(s){flt_txt}{when_txt}, newest first"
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
        when_txt = "" if _is_all_time(spec) else f" for {label_full}"
        if not rows:
            return f"{prefix}no paid grants{when_txt}."
        lines = [f"- {d}: " + ("first grant in the period" if g is None else f"{g} days after the previous grant")
                 for d, g in rows[:TOP_SHOWN * 5]]
        return f"{prefix}paid grants and gaps{when_txt}:\n" + "\n".join(lines)
    names = [m for m in spec.metrics]
    when_txt = _when_clause(spec, label_full, names)
    if spec.compare_to:
        return _render_compare(spec, who, label_full, res)
    if spec.group_by == "none":
        parts = [_metric_phrase(m, v) for m, v in zip(names, rows[0])]
        return f"{prefix}{'; '.join(parts)}{flt_txt}{when_txt}."
    if not rows:
        return f"No matching records{flt_txt}{when_txt}."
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
    return f"By {spec.group_by}, {first}{flt_txt}{when_txt}{tied}:\n" + "\n".join(lines) + more


def _compare_text(m, d):
    u = unit(m)
    pct = "n/a (previous is 0)" if d[f"{m}_pct_change"] is None else f"{d[f'{m}_pct_change']:g}%"
    return (f"{LABELS[m]} {fmt(d[m], u)} vs {fmt(d[f'{m}_previous'], u)} before, "
            f"difference {fmt(d[f'{m}_difference'], u)}, change {pct}")


def _render_compare(spec, who, label_full, res):
    pstart, pend, plabel = dates.comparison_window(spec.period, AS_OF_DATE, spec.compare_to)
    head = f"{label_full} compared with {plabel}"
    prefix = f"{who}: " if who else ""
    if spec.group_by == "none":
        d = dict(zip(res.columns, res.rows[0]))
        return f"{prefix}" + "; ".join(_compare_text(m, d) for m in spec.metrics) + f" ({head})."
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


_SPOKEN_PERIODS = {
    "today": ("today", "اليوم"), "yesterday": ("yesterday", "أمس"),
    "this_month": ("this month", "هذا الشهر"), "last_month": ("last month", "الشهر الماضي"),
    "this_year": ("this year", "هذا العام"), "last_year": ("last year", "العام الماضي"),
}
_SPOKEN_GROUPS = {
    "person": ("beneficiary", "beneficiaries", "المستفيدين"),
    "category": ("category", "categories", "الفئات"),
    "subcategory": ("subcategory", "subcategories", "الفئات الفرعية"),
    "tag": ("case type", "case types", "أنواع الحالات"),
    "month": ("month", "months", "الأشهر"),
    "year": ("year", "years", "السنوات"),
}
_SPOKEN_CATEGORIES_AR = {"cash": "المساعدات النقدية", "medical": "المساعدات الطبية", "office": "المساعدات المكتبية"}
_SPOKEN_METRICS_AR = {
    "paid_count": "عدد المنح المدفوعة", "paid_aed": "إجمالي المدفوعات", "net_paid_aed": "صافي المدفوعات بعد الاستردادات",
    "refunded_aed": "إجمالي المبالغ المستردة", "request_count": "عدد الطلبات", "requested_aed": "إجمالي المبالغ المطلوبة",
    "approved_count": "عدد الطلبات الموافق عليها", "approved_aed": "إجمالي المبالغ المعتمدة",
    "rejected_count": "عدد الطلبات المرفوضة", "pending_count": "عدد الطلبات المعلقة",
    "on_hold_count": "عدد الطلبات قيد الانتظار", "pending_requested_aed": "إجمالي المبالغ المطلوبة في الطلبات المعلقة",
    "partial_approval_count": "عدد الطلبات الموافق عليها جزئيًا", "approved_unpaid_aed": "إجمالي المبالغ المعتمدة غير المدفوعة",
    "distinct_recipients": "عدد المستفيدين الذين تلقوا دفعات", "distinct_people": "عدد المستفيدين",
    "approval_rate_pct": "نسبة الموافقة", "avg_gap_days": "متوسط الفترة بين المنح",
    "min_gap_days": "أقصر فترة بين المنح", "max_gap_days": "أطول فترة بين المنح",
    "largest_paid_aed": "أكبر منحة مدفوعة", "first_paid_date": "تاريخ أول منحة", "last_paid_date": "تاريخ آخر منحة",
}
_SPOKEN_MONTHS = (
    ("January", "يناير"), ("February", "فبراير"), ("March", "مارس"), ("April", "أبريل"),
    ("May", "مايو"), ("June", "يونيو"), ("July", "يوليو"), ("August", "أغسطس"),
    ("September", "سبتمبر"), ("October", "أكتوبر"), ("November", "نوفمبر"), ("December", "ديسمبر"),
)


def _spoken_value(value, kind, ar):
    if kind == "date":
        day = date.fromisoformat(value)
        return f"{day.day} {_SPOKEN_MONTHS[day.month - 1][ar]} {day.year}"
    if kind == "aed":
        return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    if kind == "count":
        return f"{value:,}"
    return f"{value:g}"


def _spoken_measure(value, kind, ar):
    suffix = {
        "aed": " درهم" if ar else " dirhams",
        "days": " يومًا" if ar else " days",
        "pct": " بالمئة" if ar else " percent",
    }.get(kind, "")
    return _spoken_value(value, kind, ar) + suffix


def _spoken_phrase(spec, who, res, ar):
    rows = res.rows
    empty = "لا توجد سجلات مطابقة لهذا الطلب" if ar else "There are no matching records for that request"
    if not rows:
        return empty
    count = len(rows)
    if spec.mode in ("list", "gaps"):
        is_list = spec.mode == "list"
        if ar:
            subject = f" ل{who}" if who else ""
            what = "أحدث الطلبات" if is_list else "الفترات بين المنح المدفوعة"
            if not is_list:
                return f"أعرض{subject} الفترات بين {count} من المنح المدفوعة"
            return f"أعرض {what}{subject}، وعددها {count}"
        subject = f" for {who}" if who else ""
        if is_list:
            quantity = f"{count} latest requests" if count > 1 else "latest request"
            return f"Here {'is' if count == 1 else 'are'} the {quantity}{subject}"
        return (f"Here is the single paid grant{subject}" if count == 1
                else f"Here are the intervals between {count} paid grants{subject}")

    metric = spec.metrics[0]
    kind = unit(metric)
    pos = res.columns.index(metric)
    if spec.group_by != "none":
        singular, plural, group_ar = _SPOKEN_GROUPS[spec.group_by]
        group = singular if count == 1 else plural
        # A chronological series or a comparison is best introduced by its coverage.
        if spec.group_by in ("month", "year") or spec.compare_to or kind == "date":
            if ar:
                return f"أعرض المقارنة حسب {group_ar}" if spec.compare_to else f"أعرض التفاصيل حسب {group_ar}، وعددها {count}"
            return f"Here is the {'comparison' if spec.compare_to else 'breakdown'} across {count} {group}"
        valued = [row for row in rows if row[pos] is not None]
        if not valued:
            return empty
        lowest = spec.order == "asc"
        lead = (min if lowest else max)(valued, key=lambda row: row[pos])
        if spec.include_top_ties and count > 1:
            return f"هناك تعادل بين {count} من النتائج" if ar else f"There is a tie across {count} results"
        key = lead[1] if spec.group_by == "person" else str(lead[0]).replace("_", " ")
        amount = _spoken_measure(lead[pos], kind, ar)
        if ar:
            key_ar = _SPOKEN_CATEGORIES_AR.get(key, key if spec.group_by == "person" else "النتيجة الأولى")
            return f"أعرض تفاصيل {group_ar}، {'وأقلها' if lowest else 'وأبرزها'} {key_ar} بقيمة {amount}"
        return f"Here is the breakdown across {count} {group}, with {key} {'lowest' if lowest else 'leading'} at {amount}"

    values = dict(zip(res.columns, rows[0]))
    metric = next((m for m in spec.metrics if values[m] is not None), None)
    if metric is None or (not spec.compare_to and all(
        values[m] is None or (unit(m) == "count" and values[m] == 0) for m in spec.metrics
    )):
        return empty
    value, kind = values[metric], unit(metric)
    amount = _spoken_measure(value, kind, ar)
    period = _SPOKEN_PERIODS.get(getattr(spec.period, "preset", None))
    when = f" {period[ar]}" if period and METRICS[metric].uses_period else ""
    subject = (f" ل{who}" if ar else f" for {who}") if who else ""
    label = _SPOKEN_METRICS_AR[metric] if ar else LABELS[metric].replace(" (%)", "")
    if spec.compare_to:
        previous = values[f"{metric}_previous"]
        if previous is not None:
            before = _spoken_value(previous, kind, ar)
            return (f"بلغ {label}{subject} {amount} مقابل {before} في الفترة المقارنة" if ar
                    else f"{label.capitalize()}{subject} was {amount}, compared with {before} in the comparison period")
    filters = spec.filters
    only_demographics = not any((filters.category, filters.subcategory, filters.nationality, filters.status))
    if not who and only_demographics and metric == "distinct_people" and filters.gender == "female" and filters.tags == ["divorced"]:
        return (f"بلغ عدد النساء المطلقات في السجلات {amount}{when}" if ar
                else f"There {'is' if value == 1 else 'are'} {amount} divorced {'woman' if value == 1 else 'women'} in the records{when}")
    if not who and only_demographics and not filters.gender and filters.tags == ["burn"]:
        if metric == "request_count":
            return f"بلغ عدد حالات الحروق {amount}{when}" if ar else f"The records show {amount} {'burn case' if value == 1 else 'burn cases'}{when}"
        if metric == "distinct_people":
            return f"بلغ عدد المستفيدين المصابين بحروق {amount}{when}" if ar else (
                f"{amount} {'beneficiary had a burn case' if value == 1 else 'beneficiaries had burn cases'}{when}"
            )
    if ar:
        return f"بلغ {label}{subject}{when} {amount}"
    if metric == "paid_count" and who:
        return f"Here is the summary for {who}: {amount} paid {'grant' if value == 1 else 'grants'}{when}"
    if kind == "count":
        if metric == "distinct_recipients":
            return f"{amount} {'person received' if value == 1 else 'people received'} payments{subject}{when}"
        if metric == "distinct_people":
            return f"The records show {amount} matching {'person' if value == 1 else 'people'}{subject}{when}"
        return f"The records show {amount} {label.removesuffix('s') if value == 1 else label}{subject}{when}"
    label = {"paid_aed": "total paid", "net_paid_aed": "net paid after refunds", "requested_aed": "total requested",
             "approved_aed": "total approved", "refunded_aed": "total refunded"}.get(metric, label)
    verb = "was on" if kind == "date" else "was"
    return f"The {label}{subject} {verb} {amount}{when}"


def render_spoken(spec, person, res, *, ar=False):
    """One short, grounded sentence for TTS using the rows already on screen."""
    who = None
    if person:
        who = (person.get("name_ar") if ar else None) or person["name_en"]
        who = " ".join(who.split())
    phrase = _spoken_phrase(spec, who, res, ar)
    if len(phrase.split()) > 20 and who:
        phrase = _spoken_phrase(spec, None, res, ar)
    if len(phrase.split()) > 20:
        phrase = "إليك ملخص النتائج على الشاشة" if ar else "Here is the summary of the results on screen"
    return phrase + "."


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


def _execute(run, spec, person_row, steps, *, spoken_ar=False):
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
        run.suggestions = suggestions.build(spec)
    except Exception as e:
        run.evidence, run.block, run.suggestions = None, None, []
    run.spoken_summary = render_spoken(spec, person_row, res, ar=spoken_ar)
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


def ask(session_id, question, thinking="instant", model=None, complete=None, llm_choice="local"):
    """`thinking`: mode name, int budget, "adaptive" or the old bool. adaptive = answer with budget 0 and
    retry once with the medium budget only if needs_escalation() flags the first answer."""
    if llm_choice == "cloud":
        return _ask_cloud(session_id, question, thinking, model, complete)
    budget = llm.resolve_thinking(thinking)
    if budget != "adaptive":
        return _ask_once(session_id, question, budget, model, complete)
    first = _ask_once(session_id, question, 0, model, complete)
    if not needs_escalation(first):
        first.thinking, first.thinking_budget = "adaptive", "adaptive"
        return first
    second = _ask_once(session_id, question, llm.ADAPTIVE_RETRY_BUDGET, model, complete)
    second.thinking, second.thinking_budget, second.escalated = "adaptive", "adaptive", True
    second.timing_ms = {k: first.timing_ms.get(k, 0) + second.timing_ms.get(k, 0) for k in second.timing_ms}
    second.repairs += first.repairs
    second.reasoning_tokens += first.reasoning_tokens
    return second


def _ask_cloud(session_id, question, thinking, local_model, complete):
    """Cloud first (10 s limit, billed); on any llm-stage failure fall back ONCE to the local model."""
    budget = llm.resolve_thinking(thinking)
    budget = 0 if budget == "adaptive" else budget
    first = _ask_once(session_id, question, 0, llm.cloud_model(), complete or llm.complete_json_cloud)
    first.llm = "cloud"
    if not (first.status == "error" and (first.error or {}).get("stage") == "llm"):
        return first
    from app import settings
    fb_model = local_model or settings.get("FALLBACK_LOCAL_MODEL")
    if not fb_model:
        return first
    second = _ask_once(session_id, question, budget, fb_model, None)
    second.llm, second.fallback = "local", "local"
    second.timing_ms = {k: first.timing_ms.get(k, 0) + second.timing_ms.get(k, 0) for k in second.timing_ms}
    return second


def _ask_once(session_id, question, thinking, model, complete):
    """`model` goes straight to LM Studio; nothing here lists or picks models.
    The LLM is always local (LM Studio)."""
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
    spoken_ar = bool(re.search(r"[\u0621-\u064a]", question))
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
            sess["pending"] = {"spec": spec, "model": model, "thinking": thinking, "spoken_ar": spoken_ar}
            who = _who(spec.person)
            return run.result("clarify", f"I found {len(found)} people matching '{who}'. Which one?",
                              candidates=[_public(p) for p in found], steps=steps)
        person_row = found[0]
        steps["person"] = _person_step(person_row)
    result = _execute(run, spec, person_row, steps, spoken_ar=spoken_ar)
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
    result = _execute(run, spec, found[0], steps, spoken_ar=pending["spoken_ar"])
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
