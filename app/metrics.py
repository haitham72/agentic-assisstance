"""Metric registry: the only place metric definitions live.

Every metric runs over v_exec_assistance. A metric = aggregate kind + optional base
filter + the date column its period applies to. The compiler puts base filter and
period inside the aggregate (FILTER WHERE ...), so each metric uses its own date column.
Counts and sums return 0 on no rows; averages, min and max gaps return NULL.

Canonical definitions (what user wording means)
- "grants" = paid requests (positive paid_amount AND paid_at). Not approvals.
- "approved" = approved_amount > 0 with a decision date and status approved / paid (is_granted), even if paid later.
- "requests" = every submitted purchase, including rejected, cancelled and pending ones.
- "how much did he receive" = gross paid_amount. Refunds are deducted only for explicit net amounts.
- Partial approval = the derived flag is_partial, 0 < approved_amount < requested_amount (status is
  approved or paid; partially_approved is no longer a status).
- Dates: paid metrics use paid_date, decisions decided_date, requests requested_date.
- Interval / gap = calendar days between consecutive paid grants of one person inside the period
  (SQL LAG). Same-day grants give 0; the first grant has no gap; fewer than 2 grants gives NULL.
  Example (P001, 2026): 15 Jan, 1 Mar, 1 Mar, 15 Jun, 15 Nov, 1 Dec give gaps 45, 0, 106, 153, 16,
  average 64.0.
- "Most beneficiary" = greatest total paid AED in the period, returning every tied leader; "most
  frequent" means greatest paid count instead.
- Approval rate = approved / (approved + rejected) among decided requests; pending and cancelled are
  excluded. Metric approval_rate_pct (NULL when nothing was decided).
- Growth percent: old = 0 means undefined, never infinity.
- Distinguish an unknown person (not_found) from a known person with zero grants (a row of zeros).
- Budget allocations are not a request-grain amount: never sum them over v_exec_assistance.
- Refund totals are all refunds linked to a request up to as_of; they are not "refunds issued during
  the request's paid period".
"""
from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy import Integer, Text, column, table

_COLS = {
    "assistance_id": Text, "reference": Text, "person_id": Text, "person_reference": Text,
    "name_en": Text, "name_ar": Text, "category": Text, "subcategory": Text, "description": Text,
    "status": Text, "has_documents": Integer, "requested_amount": Integer,
    "approved_amount": Integer, "paid_amount": Integer, "refunded_amount": Integer,
    "net_paid_amount": Integer, "requested_date": Text, "decided_date": Text, "paid_date": Text,
    "request_month": Text, "request_year": Integer, "approval_month": Text,
    "approval_year": Integer, "paid_month": Text, "paid_year": Integer, "is_granted": Integer,
    "is_paid": Integer, "as_of_date": Text, "days_since_request": Integer,
    "approved_unpaid_amount": Integer, "is_partial": Integer, "created_by": Text, "decided_by": Text,
    "payment_voucher": Text, "gender": Text, "nationality": Text, "photo_url": Text,
    "story": Text, "attachments_count": Integer,
}
RT = table("request_tags", column("request_id", Text), column("tag", Text))
A = table("v_exec_assistance", *[column(n, t) for n, t in _COLS.items()])

# month/year grouping column that follows each date column
MONTH_OF = {"requested_date": "request_month", "decided_date": "approval_month", "paid_date": "paid_month"}
YEAR_OF = {"requested_date": "request_year", "decided_date": "approval_year", "paid_date": "paid_year"}


@dataclass(frozen=True)
class Metric:
    name: str
    description: str                      # shown to the LLM in the prompt
    kind: str                             # date_min | date_max | count | sum | count_distinct | max | gap_avg | gap_min | gap_max
    date: str                             # date column the period applies to
    value: Optional[str] = None           # column aggregated (sum, count_distinct, max)
    where: Optional[Callable] = None      # base filter: src -> SQL expression
    uses_period: bool = True              # False: snapshot as of as_of, period ignored
    den_where: Optional[Callable] = None  # ratio_pct only: `where` is the numerator, this the denominator


def _m(*a, **k):
    m = Metric(*a, **k)
    METRICS[m.name] = m


METRICS: dict[str, Metric] = {}
_paid = lambda s: s.c.is_paid == 1
_granted = lambda s: s.c.is_granted == 1

_m("paid_count", "Number of paid grants (paid_amount > 0), dated by payment date.",
   "count", "paid_date", where=_paid)
_m("paid_aed", "Gross AED paid (refunds not deducted), dated by payment date.",
   "sum", "paid_date", value="paid_amount", where=_paid)
_m("net_paid_aed", "AED paid minus refunds, dated by payment date.",
   "sum", "paid_date", value="net_paid_amount", where=_paid)
_m("refunded_aed", "AED refunded against paid grants, dated by the grant's payment date.",
   "sum", "paid_date", value="refunded_amount", where=_paid)
_m("request_count", "Number of requests submitted (any status), dated by request date.",
   "count", "requested_date")
_m("requested_aed", "AED requested across all requests, dated by request date.",
   "sum", "requested_date", value="requested_amount")
_m("approved_count", "Number of requests approved (fully or partially, whether or not paid yet; status approved or paid), dated by decision date.",
   "count", "decided_date", where=_granted)
_m("approved_aed", "AED approved, dated by decision date.",
   "sum", "decided_date", value="approved_amount", where=_granted)
_m("rejected_count", "Number of rejected requests, dated by decision date.",
   "count", "decided_date", where=lambda s: s.c.status == "rejected")
_m("pending_count", "Requests pending right now (period ignored; dated by request date for grouping).",
   "count", "requested_date", where=lambda s: s.c.status == "pending", uses_period=False)
_m("on_hold_count", "Requests on hold right now (period ignored; dated by request date for grouping).",
   "count", "requested_date", where=lambda s: s.c.status == "on_hold", uses_period=False)
_m("pending_requested_aed", "AED requested in requests pending right now (period ignored).",
   "sum", "requested_date", value="requested_amount",
   where=lambda s: s.c.status == "pending", uses_period=False)
_m("partial_approval_count", "Approved requests where approved is less than requested (even if paid), dated by decision date.",
   "count", "decided_date", where=lambda s: (s.c.is_granted == 1) & (s.c.is_partial == 1))
_m("approved_unpaid_aed", "AED approved but not yet paid, dated by decision date.",
   "sum", "decided_date", value="approved_unpaid_amount", where=_granted)
_m("distinct_recipients", "Number of distinct people who were paid, dated by payment date.",
   "count_distinct", "paid_date", value="person_id", where=_paid)
_m("distinct_people", "Number of distinct people (applicants) with matching requests of any status, dated by request date.",
   "count_distinct", "requested_date", value="person_id")
_m("approval_rate_pct", "Approval rate in percent: approved / (approved + rejected) among decided requests, dated by decision date; NULL when none were decided. Pending and cancelled are excluded.",
   "ratio_pct", "decided_date", where=_granted,
   den_where=lambda s: (s.c.is_granted == 1) | (s.c.status == "rejected"))
_m("avg_gap_days", "Average calendar days between consecutive paid grants of the same person inside the period; NULL with fewer than 2 grants.",
   "gap_avg", "paid_date")
_m("min_gap_days", "Shortest gap in days between consecutive paid grants inside the period; NULL with fewer than 2 grants.",
   "gap_min", "paid_date")
_m("max_gap_days", "Longest gap in days between consecutive paid grants inside the period; NULL with fewer than 2 grants.",
   "gap_max", "paid_date")
_m("first_paid_date", "Date of the earliest paid grant (NULL if none), dated by payment date.",
   "date_min", "paid_date", value="paid_date", where=_paid)
_m("last_paid_date", "Date of the latest paid grant (NULL if none), dated by payment date.",
   "date_max", "paid_date", value="paid_date", where=_paid)
_m("largest_paid_aed", "Largest single paid grant in AED, dated by payment date.",
   "max", "paid_date", value="paid_amount", where=_paid)

GAP_KINDS = ("gap_avg", "gap_min", "gap_max")
DATE_KINDS = ("date_min", "date_max")

# Short labels for the template answers (unit comes from the kind: count / AED / days).
LABELS = {
    "paid_count": "paid grants", "paid_aed": "paid", "net_paid_aed": "paid after refunds",
    "refunded_aed": "refunded", "request_count": "requests", "requested_aed": "requested",
    "approved_count": "approved requests", "approved_aed": "approved",
    "rejected_count": "rejected requests", "pending_count": "pending requests", "on_hold_count": "on-hold requests",
    "pending_requested_aed": "requested in pending requests",
    "partial_approval_count": "partially approved requests", "approved_unpaid_aed": "approved but unpaid",
    "distinct_recipients": "people paid", "distinct_people": "people", "avg_gap_days": "average gap between grants",
    "approval_rate_pct": "approval rate (%)", "min_gap_days": "shortest gap between grants", "max_gap_days": "longest gap between grants",
    "largest_paid_aed": "largest single grant", "first_paid_date": "first grant date", "last_paid_date": "last grant date",
}
assert set(LABELS) == set(METRICS)


def unit(name):
    k = METRICS[name].kind
    return ("date" if k in DATE_KINDS else "days" if k in GAP_KINDS else "pct" if k == "ratio_pct"
            else "count" if k in ("count", "count_distinct") else "aed")
