"""question -> QuerySpec (one LLM call, at most one repair) -> person -> SQL -> template answer."""
import difflib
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
from app.schema import PersonRef, QuerySpec

MAX_SQL_CALLS = 2
TOP_SHOWN = 10
AS_OF_DATE = date.fromisoformat(AS_OF[:10])
SESSIONS: dict = {}   # session_id -> {"context": {...}|None, "pending": {...}|None}


class AskResult(BaseModel):
    status: str                      # answer | clarify | not_found | unsupported | chat | error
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


MAX_SESSIONS = 2000


def _session(sid):
    if sid not in SESSIONS and len(SESSIONS) >= MAX_SESSIONS:     # oldest first: bounded memory on a public link
        SESSIONS.pop(next(iter(SESSIONS)), None)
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
    def __init__(self, thinking, sql_used=0):
        self.t0 = time.perf_counter()
        self.reasoning_tokens = 0
        self.escalated = False
        self.llm_ms = self.db_ms = 0
        self.sql_calls = sql_used          # an adaptive retry continues the SAME question's budget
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
    parts = [" + ".join(v) if isinstance(v, list) else v
             for v in (getattr(f, k) for k in ("gender", "nationality", "category", "subcategory", "status")) if v]
    parts += list(f.tags)
    return ", ".join(p.replace("_", " ") for p in parts)


def _metric_phrase(m, v):
    u = unit(m)
    if v is None:
        return f"{LABELS[m]}: n/a (no data)"
    if u in ("count", "aed"):
        return f"{fmt(v, u)} {LABELS[m]}"
    return f"{LABELS[m]}: {fmt(v, u)}"


def _whole_text(spec):
    """What the share is divided by, in words."""
    whole = spec.whole()
    words = _filter_summary(whole)
    return f"all matching {words}" if words else "everything"


def _render_share(spec, who, label_full, res):
    """group_by none: the percentage with both amounts, so the denominator is visible."""
    metric = spec.metrics[0]
    d = dict(zip(res.columns, res.rows[0]))
    value, total, pct, u = d[metric], d["total"], d["pct_of_total"], unit(metric)
    when = _when_clause(spec, label_full, [metric])
    part = [who] if who and "person" in spec.share_part() else []
    part += [", ".join(str(x).replace("_", " ") for x in (v if isinstance(v, list) else [v]))
             for v in (getattr(spec.filters, k) for k in ("gender", "nationality", "category", "subcategory", "status", "tags")
                       if k in spec.share_part()) if v]
    prefix = f"{who}: " if who and "person" not in spec.share_part() else ""
    scope = _filter_summary(spec.whole())
    scope = f" ({scope})" if scope else ""
    if pct is None:
        return f"{prefix}there are no {LABELS[metric]} records{scope}{when}, so there is no percentage."
    return (f"{prefix}{float(pct):g}% ({'; '.join(part)}): {fmt(value, u)} of {fmt(total, u)} "
            f"{LABELS[metric]}{scope}{when}.")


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
        if spec.share_of:
            return _render_share(spec, who, label_full, res)
        parts = [_metric_phrase(m, v) for m, v in zip(names, rows[0])]
        return f"{prefix}{'; '.join(parts)}{flt_txt}{when_txt}."
    if not rows:
        return f"No matching records{flt_txt}{when_txt}."
    nkeys = len(cols) - len(names)
    lines = []
    for i, r in enumerate(rows[:TOP_SHOWN], 1):
        key = f"{r[1]} ({r[0]})" if spec.group_by == "person" else " ".join(str(k) for k in r[:nkeys])
        vals = "; ".join(f"{LABELS[m]} {fmt(v, unit(m))}" for m, v in zip(names, r[nkeys:]))
        if spec.is_share():
            vals = "; ".join(f"{LABELS[m]} {fmt(v, unit(m))}" for m, v in zip(names, r[nkeys:-1]))
            vals += "; share of total n/a" if r[-1] is None else f"; share of total {float(r[-1]):g}%"
        lines.append(f"{i}. {key}: {vals}")
    first = LABELS[names[0]]
    tied = " (tied)" if spec.include_top_ties and len(rows) > 1 else ""
    more = f"\n(showing {TOP_SHOWN} of {len(rows)}{'+' if res.truncated else ''})" if len(rows) > TOP_SHOWN else ""
    if spec.is_share():
        flt_txt = f" (total = {_whole_text(spec)})"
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
    if spec.share_part() and count == 1:
        pct = rows[0][-1]
        if pct is None:
            return empty
        return f"النسبة {float(pct):g} بالمئة من الإجمالي" if ar else f"That is {float(pct):g} percent of the total"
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
# A follow-up points back: a pronoun, a follow-up opener, or the previous person's name/reference.
_BACK_EN = re.compile(r"\b(he|she|him|her|his|hers|they|them|their|theirs|same|also|too|again|instead)\b"
                      r"|^\W*(and|what about|how about|then|only|but|what if)\b", re.I)
_AR_POINTERS = ("عليه", "عليها", "عليهم", "لديه", "لديها", "لديهم", "له", "لها", "لهم", "منه", "منها", "عنه", "عنها",
                "إليه", "إليها", "اليه", "اليها")
# A subjectless "he/she received/got/asked" ("كم استلم هذا العام؟") points back, unless a subject is named
# ("ماذا عن أكثر شخص استلم؟", "كم استلم المستفيدون").
_AR_HIDDEN = re.compile(r"(^|\s)(استلم|استلمت|حصل|حصلت|أخذ|اخذ|أخذت|اخذت|طلب|طلبت)"
                        r"(\s+(هذا|هذه|في|خلال|منذ|الشهر|العام|السنة|اليوم|منحة|منح|على|عليها|عليه)|\s*[؟?.!،]?\s*$)")
_AR_SUBJECT = re.compile(r"(^|\s)(من|أكثر|اكثر|أقل|اقل|أي|اي|كل|جميع)(\s|$)|مستفيد|شخص|أشخاص|اشخاص|الناس|الجميع")
_BACK_AR = re.compile(r"(^|\s)(هو|هي|له|لها|لهم|نفس|أيضا|أيضاً)(\s|[؟?.!،]|$)|ماذا عن|^\W*و"
                      r"|[\u0621-\u064a]{2,}(ه|ها|هم)(\s|[؟?.!،]|$)")


def _points_back(question):
    """The question refers to someone already mentioned: he/she/his/they, an Arabic pointer word (عليها، لديه)
    or a subjectless Arabic verb (كم استلم هذا العام؟)."""
    words = set(re.findall(r"[\u0600-\u06ff]+", question))
    return bool(_PRONOUN.search(question) or words & set(_AR_POINTERS)
                or (_AR_HIDDEN.search(question) and not _AR_SUBJECT.search(question)))


def is_follow_up(question, context):
    """Does this question build on the previous turn? Only then does the LLM see the Context line, so a
    fresh question ("how many divorced women") can never inherit the previous person, filters or period."""
    if not context:
        return False
    if _BACK_EN.search(question) or _BACK_AR.search(question) or _points_back(question):
        return True
    q = question.lower()
    ref = (context.get("person_reference") or "").lower()
    if ref and re.search(rf"\b{re.escape(ref)}\b", q):
        return True
    names = f"{context.get('name_en') or ''}".lower().split()
    return any(t in q for t in names if len(t) > 2 and t not in _STOP)


# Greetings / thanks / "test" are not questions: answer them directly (no LLM, no SQL). A message counts as
# small talk only when EVERY word is one of these, so "hi, how many grants..." still goes to the model.
_SMALL_TALK = set("""hi hello hey hiya yo hallo greetings good morning afternoon evening day there thanks thank you
thx ty ok okay cool great nice test testing bye goodbye cheers please assistant salam salaam marhaba
مرحبا مرحباً اهلا أهلا أهلاً هلا السلام عليكم وعليكم صباح مساء الخير النور شكرا شكراً تسلم مشكور يعطيك العافية
تمام ممتاز مع سلامة السلامة""".split())
CHAT_EN = ("Hi! Ask me about assistance records, for example: \"How many grants did Ahmed Al Mansoori get this year?\", "
           "\"Who received the most in 2025?\" or \"Break down paid totals by category\".")
CHAT_AR = ("مرحباً! اسألني عن سجلات المساعدات، مثلاً: \"كم منحة حصل عليها أحمد المنصوري هذا العام؟\" "
           "أو \"من استلم أكثر مبلغ في ٢٠٢٥؟\"")


def small_talk(question):
    words = re.findall(r"[\w\u0600-\u06ff]+", question.lower())
    return bool(words) and len(words) <= 6 and all(w in _SMALL_TALK for w in words)


def _get_spec(run, session_ctx, question, complete):
    """LLM call + at most one repair. Returns (spec, None) or (None, error_result)."""
    messages = [{"role": "system", "content": render_prompt()},
                {"role": "user", "content": user_message(question, session_ctx if is_follow_up(question, session_ctx) else None)}]
    schema = QuerySpec.model_json_schema()
    schema["required"] = list(dict.fromkeys(schema.get("required", []) + ["people"]))   # small models skip optional keys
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
            spec = QuerySpec.model_validate_json(out["content"])
            raw = json.loads(out["content"])
            # The person came from the REQUIRED people key (null person): that is where small models put
            # invented names. An explicit person field is trusted.
            run.person_from_people = isinstance(raw, dict) and raw.get("person") is None and bool(raw.get("people"))
            return spec, None
        except (ValidationError, ValueError) as e:
            msg = str(e)[:600]
            if attempt == 1:
                return None, run.error("validate", msg)
            run.repairs = 1
            messages += [{"role": "assistant", "content": out["content"]},
                         {"role": "user", "content": f"That JSON was invalid: {msg}\n"
                          "Return the corrected QuerySpec JSON only."}]


def _group(rows):
    """Several resolved people shown as one subject: 'Ahmed Al Mansoori and Fatima Al Zaabi (P001, P002)'."""
    def join(names, ar=False):
        return (" و".join(names) if ar else ", ".join(names[:-1]) + " and " + names[-1])
    return {"person_id": [r["person_id"] for r in rows], "person_reference": ", ".join(r["person_reference"] for r in rows),
            "names": [r["name_en"] for r in rows],
            "name_en": join([r["name_en"] for r in rows]), "name_ar": join([r["name_ar"] or r["name_en"] for r in rows], True)}


def _named_people_rows(spec, group, res):
    """Grouped by person over named people: someone with no matching records still gets a row
    (0 for counts and sums, n/a otherwise), listed after the others. No extra SQL."""
    if not (spec.people and group and spec.group_by == "person") or spec.compare_to or spec.is_share() or spec.having:
        return res
    shown = {r[0] for r in res.rows}
    zero = [0 if METRICS[m].kind in ("count", "sum") else None for m in spec.metrics]
    extra = [[ref, name, *zero] for ref, name in zip(group["person_reference"].split(", "), group["names"])
             if ref not in shown]
    return res._replace(rows=list(res.rows) + extra) if extra else res


def _execute(run, spec, person_row, steps, *, spoken_ar=False):
    """Run the compiled query for a resolved person, a _group of people, or none; build the final result."""
    start, end, label = dates.resolve(spec.period, AS_OF_DATE)
    steps["resolved_period"] = {"label": label.split(" (")[0],
                                "start": start.isoformat() if start else None,
                                "end_exclusive": end.isoformat() if end else None}
    try:
        res = run.sql(compiler.run, spec, person_row["person_id"] if person_row else None, AS_OF_DATE)
    except Exception as e:
        return run.error("db", f"{type(e).__name__}: {e}", steps)
    res = _named_people_rows(spec, person_row, res)
    steps.update(sql=res.sql_text, params=_json_safe(res.params), columns=res.columns,
                 rows=res.rows, row_count=len(res.rows), truncated=res.truncated)
    person = steps["person"] or (_person_step(person_row) if person_row else None)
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
    if person_row and isinstance(person_row["person_id"], list):   # a group lives in query_spec.people
        person_row = None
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
    if llm_choice == "openai":
        result = _ask_once(session_id, question, 0, llm.openai_model(), complete or llm.complete_json_openai)
        result.llm = "cloud"
        return result
    if llm_choice == "cloud":
        return _ask_cloud(session_id, question, thinking, model, complete)
    budget = llm.resolve_thinking(thinking)
    if budget != "adaptive":
        return _ask_once(session_id, question, budget, model, complete)
    first = _ask_once(session_id, question, 0, model, complete)
    first.thinking, first.thinking_budget = "adaptive", "adaptive"
    # The 2-call SQL cap is per QUESTION: the retry only gets what the first try left. Budget spent, or the
    # retry hits the cap -> keep the first answer.
    if not needs_escalation(first) or first.sql_calls >= MAX_SQL_CALLS:
        return first
    second = _ask_once(session_id, question, llm.ADAPTIVE_RETRY_BUDGET, model, complete, sql_used=first.sql_calls)
    if second.status == "error" and "SQL call cap" in (second.error or {}).get("message", ""):
        first.sql_calls = second.sql_calls          # report what really ran, including the retry's lookup
        first.timing_ms = {k: first.timing_ms.get(k, 0) + second.timing_ms.get(k, 0) for k in first.timing_ms}
        return first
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


# Only words that say who is COUNTED. Relationship words (husband, wife, mother, son...) describe someone
# else ("widows who lost their husbands") and must never force a gender.
_AW = r"(?<![\u0600-\u06ff])(?:و|ل|ب)?(?:ال)?(?:{})(?![\u0600-\u06ff])"   # an Arabic whole word (+ و/ال prefixes)
_GENDER_WORDS = {
    "male": re.compile(r"\b(male|males|man|men|widowers?)\b|" + _AW.format("ذكور|رجال|رجل"), re.I),
    "female": re.compile(r"\b(female|females|woman|women|ladies)\b|" + _AW.format("إناث|نساء|سيدات|امرأة|سيدة"), re.I),
}
# "male children" / "أبناء ذكور" describe dependants, not who is counted: removed before the gender check.
_GENDER_MODIFIER = re.compile(r"\b(male|female)\s+(children|kids|sons|daughters|dependants|dependents|students|relatives)\b"
                              r"|(أبناء|أطفال|أولاد|بنات|أقارب)\s+(ذكور|إناث)", re.I)


_STOP = {"al", "bin", "bint", "abu", "el"}
# Words no beneficiary name contains: a "name" made of them is the model filling the required people key.
_NOT_NAME = {"who", "whom", "whose", "what", "which", "when", "where", "how", "much", "many", "most", "least", "the", "a",
             "an", "of", "for", "in", "on", "to", "and", "or", "vs", "did", "does", "do", "get", "got", "give", "gave",
             "given", "receive", "received", "benefited", "paid", "top", "all", "everyone", "people", "person",
             "beneficiary", "beneficiaries", "we", "us", "our", "this", "that", "month", "year", "total", "sheikh",
             "office", "organisation", "organization"}


_COMMON = {"their", "there", "them", "they", "these", "those", "then", "than", "the", "العام", "الشهر", "هذا", "هذه"}
# Typed slots: a word that belongs to ANOTHER slot (category, status, tag, gender, time, amount words) is never a
# person, whatever the model put in the person/people field. Matched on normalized words.
from app.case_truth import TAGS as _TAGS          # noqa: E402
_SLOT_WORDS = (_NOT_NAME | _COMMON | {"amount", "amounts", "over", "under", "from", "since", "until", "between",
    "cash", "medical", "office", "work", "help", "aid", "assistance", "support", "money", "grant", "grants",
    "request", "requests", "application", "applications", "pending", "approved", "rejected", "cancelled", "hold",
    "male", "males", "female", "females", "men", "man", "women", "woman", "ladies", "widow", "widows", "widowers",
    "today", "yesterday", "week", "weeks", "months", "years", "quarter", "last", "next", "ago", "days", "day",
    "category", "categories", "status", "average", "count", "number",
    "نقدية", "نقدي", "طبية", "طبي", "مكتب", "مساعدة", "مساعدات", "منحة", "منح", "دعم", "طلب", "طلبات",
    "نساء", "رجال", "ذكور", "اناث", "سيدات", "ارامل", "ارمله", "شهر", "سنه", "اسبوع", "يوم", "اليوم", "امس",
    "على", "في", "من", "عن", "الى", "مع", "او", "كم", "ماذا", "هل", "لكل", "حسب", "عدد", "مبلغ", "كل", "جميع",
    "حصل", "حصلت", "حصلن", "استلم", "استلمت", "اللواتي", "الذين", "التي", "الذي"}
    | {people.norm(w) for w in _AR_POINTERS}
    | {w for t in _TAGS for w in t.split("_")}
    | {w for sub in ("family_support", "rent", "school_fees", "debt", "emergency", "treatment", "medication",
                     "surgery", "rehabilitation", "equipment", "small_business_supplies", "training", "workspace")
       for w in sub.split("_")})


def _slot_word(w):
    return people.norm(w) in _SLOT_WORDS or w.lower() in _SLOT_WORDS


def _only_slot_words(p):
    """A PersonName made only of other slots' words ("medical", "women", "this month") is not a person."""
    words = [w for w in p.name.split() if people.norm(w) not in people.NAME_STOP] if hasattr(p, "name") else []
    return bool(words) and all(_slot_word(w) for w in words)


def _question_names(question):
    """Words of the question that are (or sound like) a beneficiary's name, plus P-references / Emirates IDs.
    Empty = the question names nobody, so any person the model added is invented."""
    known = {w for _, _, _, every in people._index()[0] for w in every if len(w) > 2}
    q = question.lower()
    found = re.findall(r"\bp\d{3}\b|784-\d{4}-\d{7}-\d", q)
    for w in people.name_words(" ".join(re.findall(r"[a-z0-9]+|[\u0600-\u06ff]+", q))):
        if len(w) > 2 and not _slot_word(w) and any(people.similar(w, n) for n in known):
            found.append(w)
    return found


def _grounded(p, question):
    """Is this people entry actually in the question? (Small models copy names from the examples.)"""
    q = question.lower()
    if hasattr(p, "reference"):
        return re.search(rf"\b{re.escape(p.reference.lower())}\b", q) is not None
    if hasattr(p, "emirates_id"):
        return p.emirates_id in question
    if any(t in _NOT_NAME for t in p.name.lower().split()) or _only_slot_words(p):
        return False
    # Whole words or sound-alikes (Roshet ~ Rashed); never a substring (Ali in "qualify").
    words = set(people.name_words(" ".join(re.findall(r"[a-z0-9]+|[\u0600-\u06ff]+", q))))
    tokens = [t for t in people.name_words(p.name) if len(t) > 2]
    if any(people.similar(t, w) for t in tokens for w in words):
        return True
    if _ARABIC_RE.search(question) and not _ARABIC_RE.search(p.name):
        # Arabic question, English name (the model transliterated): look for that person's Arabic name instead.
        try:
            ar = {w for _, en, a in people.directory() if any(t in people.name_words(en) for t in tokens)
                  for w in people.name_words(a) if len(w) > 2}
        except Exception:
            return True                     # cannot check: let the lookup decide
        return bool(ar & words)
    return False


_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_COMBINED = re.compile(r"\b(together|combined|altogether|in total|total of|sum of)\b|معا|معاً|مجموع|إجمالي|بالمجموع", re.I)
_BREAKDOWN = re.compile(r"\b(by|per|each)\s+(category|categories|subcategory|type|month|year|quarter|status|tag)\b|حسب|لكل", re.I)
_EVERYONE = re.compile(r"\b(everyone|everybody|overall|in general|all (beneficiaries|people|recipients|of them))\b"
                       r"|الجميع|الكل|جميع المستفيدين", re.I)
# A full question of its own ("And how many grants were paid this year?", "And who received the most?"): the
# previous person is NOT forced back in; the model still sees the context and decides.
_STANDALONE = re.compile(r"\b(how many|how much|who|whom|which|show|list|top|most|least|highest|lowest|total|count)\b"
                         r"|(^|[\sو])(كم|من|أي|اي|أكثر|اكثر|أقل|اقل|أعلى|اعلى|اعرض|أعرض)(\s|$)", re.I)
_PRONOUN = re.compile(r"\b(he|him|his|she|her|hers|they|them|their)\b|(^|\s)(هو|هي|له|لها)(\s|[؟?.!،]|$)", re.I)


def _from_context(p, context):
    """Is this entry the previous turn's person (or one of its people)? A follow-up may name them only as "his"."""
    if not context:
        return False
    refs = {(context.get("person_reference") or "").upper()} | {
        (e.get("reference") or "").upper() for e in (context.get("query_spec") or {}).get("people") or []}
    names = [context.get("name_en") or ""] + [e.get("name") or "" for e in (context.get("query_spec") or {}).get("people") or []]
    if hasattr(p, "reference"):
        return p.reference.upper() in refs
    if hasattr(p, "name"):
        return any(n and set(p.name.lower().split()) <= set(n.lower().split()) for n in names)
    return False


def _ground_people(question, spec, follow_up=False, from_people=True, context=None):
    """Drop people the model invented: a name is dropped only when the question names NOBODY (no word that is or
    sounds like a beneficiary's name). When the question does name someone, the model's spelling is kept even if
    it differs (it may correct a misheard "Roshet" to "Rashed"): the lookup then answers, asks "did you mean",
    or says not found. Never a silent "everyone" for a named person.
    Several entries: those that match the question win. spec.person from the follow-up context stays, unless the
    question names someone new and never refers back to it ("what about Fatima?" replaces the previous person).
    Result: one person left = an ordinary person question; two or more = people."""
    try:
        names = _question_names(question)
    except Exception:
        return spec                          # cannot read the name list: change nothing
    if _only_slot_words(spec.person) or any(_only_slot_words(p) for p in spec.people):   # typed-slot guard
        spec = spec.model_copy(update={"person": None if _only_slot_words(spec.person) else spec.person,
                                       "people": [p for p in spec.people if not _only_slot_words(p)]})
    if (follow_up and context and spec.person is None and not spec.people and not names
            and spec.group_by != "person" and not _EVERYONE.search(question)
            and (_points_back(question) or not _STANDALONE.search(question))):
        # A follow-up that names nobody ("and for medical only?") keeps the previous person or group; the model
        # sometimes drops them, which would silently widen the answer to everyone.
        prev = context.get("query_spec") or {}
        group = prev.get("people") or []
        if len(group) > 1:
            d = spec.model_dump(mode="json")
            d["people"] = group
            if d["group_by"] == "none":
                d["group_by"] = prev.get("group_by", "none")       # same shape as before: per person or combined
            return QuerySpec.model_validate(d)
        if context.get("person_reference"):
            return spec.model_copy(update={"person": PersonRef(reference=context["person_reference"])})
    if not spec.people:
        if (spec.person is not None and from_people and not follow_up and not names
                and not _grounded(spec.person, question)):
            return spec.model_copy(update={"person": None})      # the question names nobody
        return spec
    keep = [p for p in spec.people if _grounded(p, question) or (follow_up and _from_context(p, context))]
    if not keep and names and spec.person is None:
        keep = [p for p in spec.people if not hasattr(p, "name") or not any(t in _NOT_NAME for t in p.name.lower().split())]
    person = spec.person
    if person is not None and keep and not _grounded(person, question) and not _PRONOUN.search(question):
        person = None
    named = ([person] if person is not None else []) + [p for p in keep if p != person]
    d = spec.model_dump(mode="json")
    d["person"] = named[0].model_dump(mode="json") if len(named) == 1 else None
    d["people"] = [p.model_dump(mode="json") for p in named[:5]] if len(named) > 1 else []
    if len(named) > 1 and d["mode"] == "aggregate" and not d.get("compare_to"):
        if d["group_by"] == "none" and not _COMBINED.search(question) and not _BREAKDOWN.search(question):
            d["group_by"] = "person"        # several named people: one row each, unless combined or another breakdown
        elif d["group_by"] == "person" and _COMBINED.search(question):
            d["group_by"] = "none"          # "combined / together": one figure for the group
    return QuerySpec.model_validate(d)


def _literal_gender(question, spec):
    """An explicit gender word in the question wins over the model's guess (small models flip
    e.g. "male widows" to female). Only when exactly one gender is named; otherwise keep the spec."""
    q = _GENDER_MODIFIER.sub(" ", question)
    named = [g for g, rx in _GENDER_WORDS.items() if rx.search(q)]
    if len(named) != 1 or spec.filters.gender == named[0]:
        return spec
    return spec.model_copy(update={"filters": spec.filters.model_copy(update={"gender": named[0]})})


# A question asking for a share. "بالنسبة" ("as for") is not one.
_PERCENT = re.compile(r"%|\bper\s?cent\w*|\bpercentages?\b|\bproportion\b|\bfraction\b|\bshare\b"
                      r"|(?<![\u0600-\u06ff])(?:و|ك)?(?:ال)?نسب[ةه]?(?![\u0600-\u06ff])|بالمئة|بالمائة|في المئة|مئوي|حصة", re.I)
_SPLIT = re.compile(r"\b(by|per|each|which|breakdown|break|split|percentages)\b|حسب|لكل|توزيع|(?<![\u0600-\u06ff])(أي|اي)\s", re.I)
NO_TOTAL = "I can't tell which total this percentage should be measured against."


def _check_share(question, spec):
    """A percentage is answered only when its whole is certain. Returns (spec, None) or (spec, reason)."""
    if spec.mode != "aggregate":
        return spec, None
    first = METRICS[spec.metrics[0]]
    asked = bool(_PERCENT.search(question))
    if first.kind == "ratio_pct":      # approval rate narrowed to one status is 0% or 100% by construction
        return spec, NO_TOTAL if spec.filters.status else None
    if spec.compare_to or not (asked or spec.is_share()):
        return spec, None
    part = spec.share_part()
    if "status" in part and first.where is not None:     # the metric already fixes the status: always 100%
        return spec, NO_TOTAL
    if spec.group_by in ("month", "year") and spec.is_share():
        start, end, _ = dates.resolve(spec.period, AS_OF_DATE)
        if start is not None and (end - start).days <= (31 if spec.group_by == "month" else 366):
            return spec, NO_TOTAL       # one month of one month
    if part or not asked:
        if part and spec.group_by != "none" and not spec.show_share:
            spec = spec.model_copy(update={"show_share": True})
        return spec, None
    if spec.group_by == "none" or first.kind not in ("count", "sum"):
        return spec, NO_TOTAL           # nothing says which filter is being measured
    scope = set(spec.filtered()) - ({"category"} if spec.group_by == "subcategory" else set())
    if scope and not _SPLIT.search(question):
        return spec, NO_TOTAL           # "what % went to women", grouped by something else
    return spec.model_copy(update={"show_share": True}), None


def _ask_once(session_id, question, thinking, model, complete, sql_used=0):
    """`model` goes straight to LM Studio; nothing here lists or picks models.
    The LLM is always local (LM Studio). `sql_used`: data SQL calls this question already made."""
    complete = complete or llm.complete_json
    run = _Run(thinking, sql_used)
    run.model = model
    sess = _session(session_id)
    sess["pending"] = None
    if not model:
        return run.error("llm", "model is required")
    if small_talk(question):
        ar = bool(re.search(r"[\u0621-\u064a]", question))
        run.spoken_summary = "مرحباً، كيف أساعدك في سجلات المساعدات؟" if ar else "Hi! What would you like to know about the assistance records?"
        return run.result("chat", CHAT_AR if ar else CHAT_EN)
    spec, err = _get_spec(run, sess["context"], question, complete)
    if err:
        return err
    spec = _literal_gender(question, spec)
    try:
        follow_up = is_follow_up(question, sess["context"])
        spec = _ground_people(question, spec, follow_up, getattr(run, "person_from_people", False),
                              sess["context"] if follow_up else None)
    except ValidationError as e:
        return run.error("validate", str(e)[:600])
    no_total = None
    if spec.mode != "unsupported":
        spec, no_total = _check_share(question, spec)
    steps = _steps(query_spec=_spec_json(spec))
    if no_total:
        return run.result("unsupported", f"I can't answer that yet: {no_total}", steps=steps)
    if spec.mode == "unsupported":      # honest "can't answer yet": no person lookup, no SQL
        return run.result("unsupported", f"I can't answer that yet: {spec.reason}", steps=steps)
    spoken_ar = bool(re.search(r"[\u0621-\u064a]", question))
    person_row = None
    if spec.people:
        return _resolve_people(run, sess, spec, model, thinking, spoken_ar, steps, session_id)
    auto = None
    if spec.person is not None:
        try:
            [(kind, found)] = run.sql(people.lookup_many, [spec.person])     # names matched in Python, ONE query
        except Exception as e:
            return run.error("person", f"{type(e).__name__}: {e}", steps)
        who = _who(spec.person)
        pending = {"spec": spec, "model": model, "thinking": thinking, "spoken_ar": spoken_ar}
        if not found:
            close = _did_you_mean(run, question)
            if close:
                sess["pending"] = pending
                return run.result("clarify", f"I couldn't find '{who}'. Did you mean one of these?",
                                  candidates=[_public(p) for p in close], steps=steps)
            return run.result("not_found", f"I couldn't find anyone matching '{who}'.", steps=steps)
        if kind == "suggest":
            sess["pending"] = pending
            return run.result("clarify", f"I couldn't find '{who}'. Did you mean one of these?",
                              candidates=[_public(p) for p in found], steps=steps)
        if len(found) > 1:
            sess["pending"] = pending
            return run.result("clarify", f"I found {len(found)} people matching '{who}'. Which one?",
                              candidates=[_public(p) for p in found], steps=steps)
        person_row = found[0]
        steps["person"] = _person_step(person_row)
        auto = [(who, person_row)] if kind == "auto" else None
    result = _execute(run, spec, person_row, steps, spoken_ar=spoken_ar)
    if result.status == "answer":
        _note_matches(result, auto, spoken_ar)
        _remember(session_id, spec, person_row)
    return result


def _note_matches(result, matches, ar):
    """A misheard full name was matched automatically: say so, so a wrong match is never silent."""
    if not matches:
        return
    said = "; ".join(f"'{w}' = {r['name_en']} ({r['person_reference']})" for w, r in matches)
    result.answer = f"Closest match: {said}.\n{result.answer}"
    names = "، ".join((r["name_ar"] or r["name_en"]) if ar else r["name_en"] for _, r in matches)
    if result.spoken_summary:
        result.spoken_summary = (f"أقرب اسم: {names}. " if ar else f"Closest match: {names}. ") + result.spoken_summary
    result.steps["person_match"] = [{"said": w, "person_reference": r["person_reference"]} for w, r in matches]


def _did_you_mean(run, question):
    """The model's spelling matched nobody: offer people whose name sounds like a name word of the QUESTION
    itself (the 2nd and last SQL call; it can only lead to a clarify)."""
    try:
        refs = list(dict.fromkeys(r for w in _question_names(question) for r in people.suggest(w)))[:5]
        return run.sql(people.find_by_references, refs) if refs else []
    except Exception:
        return []


def _resolve_people(run, sess, spec, model, thinking, spoken_ar, steps, session_id):
    """spec.people: ONE lookup for all names, then not_found / clarify (first ambiguous name) / answer."""
    try:
        looked = run.sql(people.lookup_many, spec.people)          # names matched in Python, ONE query
    except Exception as e:
        return run.error("person", f"{type(e).__name__}: {e}", steps)
    found = [hits for _, hits in looked]
    for i, (p, (kind, hits)) in enumerate(zip(spec.people, looked)):
        if not hits:
            return run.result("not_found", f"I couldn't find anyone matching '{_who(p)}'.", steps=steps)
        if kind == "suggest":
            sess["pending"] = {"spec": spec, "model": model, "thinking": thinking, "spoken_ar": spoken_ar, "people_index": i}
            return run.result("clarify", f"I couldn't find '{_who(p)}'. Did you mean one of these?",
                              candidates=[_public(h) for h in hits], steps=steps)
    auto = [(_who(p), hits[0]) for p, (kind, hits) in zip(spec.people, looked) if kind == "auto"]
    for i, (p, hits) in enumerate(zip(spec.people, found)):
        if len(hits) > 1:
            sess["pending"] = {"spec": spec, "model": model, "thinking": thinking, "spoken_ar": spoken_ar, "people_index": i}
            return run.result("clarify", f"I found {len(hits)} people matching '{_who(p)}'. Which one?",
                              candidates=[_public(h) for h in hits], steps=steps)
    rows = list({h[0]["person_id"]: h[0] for h in found}.values())     # same person named twice counts once
    if len(rows) == 1 and spec.group_by == "person":                   # one real person: no per-person breakdown
        spec = spec.model_copy(update={"group_by": "none"})
        steps["query_spec"] = _spec_json(spec)
    steps["people"] = [_person_step(r) for r in rows]
    group = rows[0] if len(rows) == 1 else _group(rows)
    if len(rows) == 1:
        steps["person"] = _person_step(group)
    result = _execute(run, spec, group, steps, spoken_ar=spoken_ar)
    if result.status == "answer":
        sess["pending"] = None
        _note_matches(result, auto, spoken_ar)
        _remember(session_id, spec, group)
    return result


def choose(session_id, person_reference):
    sess = _session(session_id)
    pending = sess.get("pending")
    run = _Run(pending["thinking"] if pending else 0)
    if not pending:
        return run.error("person", "nothing to choose: no pending clarification for this session")
    run.model = pending["model"]
    spec = pending["spec"]
    if "people_index" in pending:           # a multi-person question: pin that name, then resolve all again
        named = list(spec.people)
        named[pending["people_index"]] = PersonRef(reference=person_reference)
        spec = spec.model_copy(update={"people": named})
        return _resolve_people(run, sess, spec, run.model, pending["thinking"], pending["spoken_ar"],
                               _steps(query_spec=_spec_json(spec)), session_id)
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
