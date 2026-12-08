"""System prompt rendered from code (metrics from app/metrics.py, ranges from app/dates.py)."""
import json

from app.db import AS_OF
from app.case_truth import TAGS
from app.metrics import METRICS
from app.schema import QuerySpec

# (user wording, optional context, QuerySpec JSON). Different people/periods/wording than the golden set.
# tests/test_prompt.py validates every one with Pydantic.
EXAMPLES = [
    ("Predict how much we will pay next month.", None,
     {"mode": "unsupported", "reason": "forecasts are not available", "person": None, "metrics": [],
      "period": {"mode": "preset", "preset": "all_time"}}),
    ("What share of last month's payments went to each category, in percent?", None,
     {"person": None, "metrics": ["paid_aed"], "period": {"mode": "preset", "preset": "last_month"},
      "group_by": "category", "show_share": True}),
    ("Did Rashid Al Ketbi get more this month than last month?", None,
     {"person": {"name": "Rashid Al Ketbi"}, "metrics": ["paid_aed"], "period": {"mode": "preset", "preset": "this_month"},
      "compare_to": "previous_period"}),
    ("Which people were paid more than 5 times in the last 90 days?", None,
     {"person": None, "metrics": ["paid_count"], "period": {"mode": "relative", "amount": 90, "unit": "days", "alignment": "rolling"},
      "group_by": "person", "having": [{"metric": "paid_count", "op": "gt", "value": 5}]}),
    ("List the days between each of P019's payments in 2025.", None,
     {"mode": "gaps", "person": {"reference": "P019"}, "metrics": [], "period": {"mode": "calendar_year", "year": 2025}}),
    ("How many burn cases did we have in 2025?", None,
     {"person": None, "metrics": ["request_count"], "period": {"mode": "calendar_year", "year": 2025},
      "filters": {"tags": ["burn"]}}),
    ("How many widowed applicants had fire cases?", None,
     {"person": None, "metrics": ["distinct_people"], "period": {"mode": "preset", "preset": "all_time"},
      "filters": {"tags": ["widowed", "fire"]}}),
    ("Compare what Saeed and P017 got in cash and medical in 2025.", None,
     {"person": None, "people": [{"name": "Saeed"}, {"reference": "P017"}], "metrics": ["paid_aed"],
      "period": {"mode": "calendar_year", "year": 2025}, "filters": {"category": ["cash", "medical"]}, "group_by": "person"}),
    ("How often has P017 been paid ever?", None,
     {"person": {"reference": "P017"}, "metrics": ["paid_count"], "period": {"mode": "preset", "preset": "all_time"}}),
    ("How much was Layla Hamdan given in total this month?", None,
     {"person": {"name": "Layla Hamdan"}, "metrics": ["paid_aed"], "period": {"mode": "preset", "preset": "this_month"}}),
    ("How much did P019 actually receive in Q2 2025?", None,
     {"person": {"reference": "P019"}, "metrics": ["paid_aed"],
      "period": {"mode": "absolute", "start": "2025-04-01", "end": "2025-07-01"}}),
    ("List the three latest applications of Layla Hamdan.", None,
     {"mode": "list", "person": {"name": "Layla Hamdan"}, "metrics": [], "period": {"mode": "preset", "preset": "all_time"}, "limit": 3}),
    ("Which person was paid the largest total in Q3 2025?", None,
     {"person": None, "metrics": ["paid_aed"], "group_by": "person", "order": "desc", "include_top_ties": True,
      "period": {"mode": "absolute", "start": "2025-07-01", "end": "2025-10-01"}}),
    ("Who got the highest total paid out so far this year?", None,
     {"person": None, "metrics": ["paid_aed"], "group_by": "person", "order": "desc", "include_top_ties": True,
      "period": {"mode": "preset", "preset": "this_year"}}),
    ("Which beneficiary had the biggest payouts in the previous month?", None,
     {"person": None, "metrics": ["paid_aed"], "group_by": "person", "order": "desc", "include_top_ties": True,
      "period": {"mode": "preset", "preset": "last_month"}}),
    ("Give me paid totals for every month of 2025.", None,
     {"person": None, "metrics": ["paid_aed"], "period": {"mode": "calendar_year", "year": 2025}, "group_by": "month"}),
    ("Show paid totals by category during Q4 2024.", None,
     {"person": None, "metrics": ["paid_aed", "paid_count"], "group_by": "category",
      "period": {"mode": "absolute", "start": "2024-10-01", "end": "2025-01-01"}}),
    ("How many different people got office help in March 2025?", None,
     {"person": None, "metrics": ["distinct_recipients"], "filters": {"category": "office"},
      "period": {"mode": "calendar_month", "month": 3, "year": 2025}}),
    ("كم مبلغ المساعدات الطبية في أبريل ٢٠٢٥؟", None,
     {"person": None, "metrics": ["paid_aed"], "filters": {"category": "medical"},
      "period": {"mode": "calendar_month", "month": 4, "year": 2025}}),
    ("How much did Omar get after refunds last June?", None,
     {"person": {"name": "Omar"}, "metrics": ["net_paid_aed"],
      "period": {"mode": "calendar_month", "month": 6}}),
    ("What was the longest gap between P036's grants over the past 90 days?", None,
     {"person": {"reference": "P036"}, "metrics": ["max_gap_days"],
      "period": {"mode": "relative", "amount": 90, "unit": "days", "alignment": "rolling"}}),
    ("Show the 5 people with the most requests in the last 6 completed months.", None,
     {"person": None, "metrics": ["request_count"], "group_by": "person", "order": "desc", "limit": 5,
      "period": {"mode": "relative", "amount": 6, "unit": "months", "alignment": "completed"}}),
    ("And in 2024 instead?",
     'previous person = P013 (Rashid Al Ketbi); previous query = {"person": {"reference": "P013"}, '
     '"metrics": ["paid_aed"], "filters": {"category": "medical"}, "period": {"mode": "preset", "preset": "last_year"}}',
     {"person": {"reference": "P013"}, "metrics": ["paid_aed"], "filters": {"category": "medical"},
      "period": {"mode": "calendar_year", "year": 2024}}),
]


def _j(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def _ordered(spec):
    """Keys in schema order (mode, person, metrics, period, ...): models copy the key order of the
    examples, and an optional key placed last (period) is easily skipped."""
    return {k: spec[k] for k in QuerySpec.model_fields if k in spec}


def user_message(question, context=None):
    """context: None or {"person_reference","name_en","query_spec"} from the previous turn."""
    if not context:
        return question
    who = f"{context['person_reference']} ({context['name_en']})" if context.get("person_reference") else "none"
    group = (context.get("query_spec") or {}).get("people") or []
    if group:        # a multi-person answer: the follow-up keeps the same people unless it names someone new
        return f"{question}\n\nContext: previous people = {_j(group)}; previous query = {_j(context['query_spec'])}"
    return f"{question}\n\nContext: previous person = {who}; previous query = {_j(context['query_spec'])}"


def render_prompt():
    metrics = "\n".join(f"- {m.name}: {m.description}" for m in METRICS.values())
    ex = []
    for q, ctx, spec in EXAMPLES:
        ex.append(f"User: {user_message(q, None) if not ctx else q + chr(10) + 'Context: ' + ctx}\nJSON: {_j(_ordered(spec))}")
    examples = "\n\n".join(ex)
    tag_list = ", ".join(TAGS)
    return f"""You turn questions about financial assistance records (English or Arabic) into one QuerySpec JSON object. Reply with JSON only. You never write SQL, never calculate dates, never look up IDs: Python does that.
Today is {AS_OF[:10]} (as_of). Never compute dates yourself: pick a DateRange and Python resolves it.

Data: each request is approved or rejected, then paid (a "grant" = a paid request), and part may be refunded later. Categories: cash, medical, office ("office help", "work"). Statuses: pending, on_hold ("on hold"), approved, paid, rejected, cancelled. Amounts are AED.

RULES
- Pick the metrics that answer the question (1 to 4).
- Vocabulary: "grants", "paid grants" = paid_count. "receive", "received", "got", "given", "paid", "how much assistance" = paid_aed (gross). Only "net", "after refunds" or "minus refunds" = net_paid_aed. "requests", "applications", "asked" = request_count. "how many people / beneficiaries / women / men" (counting people) = distinct_people (or distinct_recipients if paid). "interval", "grant interval", "average interval" = avg_gap_days (group_by "none" for a person). "When did X first / last receive" = first_paid_date / last_paid_date. Arabic: "كم منحة" / "عدد المنح" = paid_count; "كم مبلغ" / "كم استلم من المال" = paid_aed.
- "mode": "aggregate" (numbers, default), "list" (show the individual requests, newest first) or "gaps" (one person's paid dates with the days since their previous paid grant; needs a person, metrics []).
- period is ALWAYS required. Use the time wording of the question (this year, last month, in 2024, last 30 days, ...). A question with no time wording at all means {{"mode":"preset","preset":"all_time"}}, written out explicitly.
- A duration describing the dataset or archive (such as "the three-year archive") means its full coverage: use preset all_time. Use a relative period only for an explicit window such as "the past three years".
- "this year", "last year", "this month", "last month", "today", "yesterday": ALWAYS use mode preset, never calendar_year, calendar_month or absolute.
- group_by: "none" (default), "person" (who / top / ranking), "category", "subcategory", "month", "year". "yearly", "by year", "each year" = group_by "year" with all_time (unless a range is given, never this_year). Month and year groups use the metric's own date.
- Ranking ("who ... most / largest / highest", "top beneficiary", "biggest"): ALWAYS group_by person, order desc, include_top_ties true, the metric asked about, AND the period. "which month/category ... highest/most/lowest": group_by month/category, order desc/asc, include_top_ties true. "Top N" = limit N, no ties. "break down ... by category" uses ["paid_count", "paid_aed"]. "order" sorts by the FIRST METRIC VALUE, not by date. For "per month", "monthly", "each year" breakdowns leave "order" out and never use include_top_ties.
- filters: category (cash|medical|office), subcategory, status (pending|on_hold|approved|paid|rejected|cancelled), nationality, gender (male|female). Use them for "medical assistance", "office help" / "work support" (= office), "rejected", "on hold", "Egyptian", "women" etc. Several categories ("cash and medical") = a list: {{"category":["cash","medical"]}}.
- limit: 1 to 200 (default 50).
- compare_to: for "compared with / vs / more than before / than last year": set period to the CURRENT period and compare_to to "same_period_last_year" or "previous_period" (e.g. this month vs last month). Python adds the previous value, difference and percent change.
- having: for "who has more than / at least / fewer than N ..." add group_by person and having clauses [{{"metric":..., "op":"gt|gte|lt|lte|eq", "value":N}}]; the metric can also be one not listed in metrics (e.g. paid_count with metrics [paid_aed]).
- tags: a case-type filter: filters.tags (all must match), group_by "tag" counts cases per tag. Tags: {tag_list}. "burn cases" = request_count with tags [burn]; "top issues for divorced women" = group_by tag, request_count, filters tags [divorced] and gender female.
- show_share: for "what percent / share of the total ... went to X": group_by category (or person, subcategory), first metric the amount or count, show_share true. The answer row for X has pct_of_total.
- If the question needs something these fields cannot express (a forecast, a ratio of two other metrics or ratio, anything not listed here), do NOT guess a different query: reply with "mode":"unsupported" and a short "reason" (person null, metrics [], period all_time). A wrong number is worse than "I can't answer that yet".

PERSON
- If the user gave an Emirates ID (784-YYYY-NNNNNNN-C) use person.emirates_id. If the user wrote a name, copy it exactly as written into person.name (e.g. {{"name":"Saeed"}}). If they wrote a reference like P017, use person.reference. Never invent a reference. Never pick between people with the same name: Python asks the user.
- 2-5 named people ("X and Y"): person null, people [{{"name":"X"}},{{"name":"Y"}}]; "compare"/"each"/"vs" = group_by person.
- "the Sheikh", "we", "us", "the office", "the organisation" mean everyone: "person": null. No person mentioned = "person": null (all people). "person" is always required.
- Follow-ups ("he", "his", "and last year?", "what about medical only?"): the message ends with a Context line. Reuse its person (as person.reference) and its previous query, changing only what the user mentions. A new name replaces the context person.

METRICS (use these names only)
{metrics}

PERIOD (DateRange, field "mode")
- {{"mode":"preset","preset":"today|yesterday|this_month|last_month|this_year|last_year|all_time"}} (use these first)
- {{"mode":"relative","amount":N,"unit":"days|weeks|months|years","alignment":"rolling|completed"}}: rolling = last N units up to today ("past 90 days", "last 12 months"); completed = N full units before the current one.
- {{"mode":"calendar_month","month":1-12,"year":optional}}: omit year for "last June" (the most recent June that has ended).
- {{"mode":"calendar_year","year":YYYY}}
- {{"mode":"absolute","start":"YYYY-MM-DD","end":"YYYY-MM-DD"}}: end is exclusive (quarters, custom ranges).
Phrase examples:
- "this year" -> {{"mode":"preset","preset":"this_year"}}
- "this month" -> {{"mode":"preset","preset":"this_month"}}
- "last month" -> {{"mode":"preset","preset":"last_month"}}
- "last June" -> {{"mode":"calendar_month","month":6}}
- "last 5 months" -> {{"mode":"relative","amount":5,"unit":"months","alignment":"rolling"}}
- "in 2024" -> {{"mode":"calendar_year","year":2024}}

EXAMPLES

{examples}
"""


def prompt_tokens():
    """Rough size: characters / 4."""
    return len(render_prompt()) // 4
