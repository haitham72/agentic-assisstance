"""2-3 follow-up chips per answer, built by Python from the QuerySpec's shape (never by the LLM).

Every chip has a deterministic QuerySpec variant (`variant()`); tests compile each one, so a chip is
only offered when the engine can actually answer it. The question text is phrased relative to the
session context ("Break it down by category"): the follow-up rules in the prompt carry the person and
the previous query forward.
"""
from app.metrics import DATE_KINDS, GAP_KINDS, METRICS
from app.schema import QuerySpec

# key -> (label, question)
TEXT = {
    "by_category": ("Break it down by category", "Break it down by category"),
    "compare_last_year": ("Compare with last year", "Compare it with the same period last year"),
    "documents": ("Show the requests", "Show the individual requests"),
    "top5": ("Show the top 5", "Show the top 5"),
    "last_month": ("Same for last month", "Same for last month"),
    "percentages": ("Show as percentages", "Show it as percentages of the total"),
    "who_most": ("Who received the most?", "Who received the most?"),
    "total_paid": ("Total paid for these", "How much was paid in total for these?"),
    "avg_gap": ("Average gap between grants", "What is the average gap between the grants?"),
    "by_month": ("Show it by month", "Show it by month"),
}
PAID = ("paid_count", "paid_aed", "net_paid_aed", "refunded_aed", "largest_paid_aed", "distinct_recipients")
SNAPSHOT_OR_SPECIAL = lambda m: METRICS[m].kind in GAP_KINDS + DATE_KINDS or not METRICS[m].uses_period


def _is_all_time(spec):
    return spec.period.mode == "preset" and spec.period.preset == "all_time"


def applicable(spec: QuerySpec):
    """Keys that make sense for this shape, in priority order (at most 3 are shown)."""
    if spec.mode in ("unsupported",):
        return []
    if spec.mode == "list":
        return ["total_paid"]
    if spec.mode == "gaps":
        return ["avg_gap"]
    m0 = spec.metrics[0]
    out = []
    if spec.group_by == "none":
        if spec.person is not None:
            out = ["by_category", "compare_last_year", "documents"]
        else:
            out = ["by_category", "who_most" if m0 in PAID and m0 != "distinct_recipients" else "by_month", "compare_last_year"]
    elif spec.group_by == "person":
        out = ["top5", "last_month", "percentages"]
    elif spec.group_by in ("category", "subcategory", "tag"):
        out = ["percentages", "last_month", "by_month"]
    elif spec.group_by in ("month", "year"):
        out = ["by_category", "who_most", "last_month"]
    keep = []
    for k in out:
        try:
            variant(spec, k)
        except ValueError:
            continue
        keep.append(k)
    return keep[:3]


def variant(spec: QuerySpec, key: str) -> QuerySpec:
    """The QuerySpec the chip stands for. ValueError if it does not apply or would be invalid."""
    d = spec.model_dump(mode="json", exclude_none=False)
    m0 = spec.metrics[0] if spec.metrics else None
    d.update(compare_to=None, show_share=False, share_of=[], having=[], include_top_ties=False, order=None, mode="aggregate",
             reason=None)
    if key == "by_category":
        d.update(group_by="category", limit=50)
    elif key == "by_month":
        d.update(group_by="month")
    elif key == "compare_last_year":
        if _is_all_time(spec) or SNAPSHOT_OR_SPECIAL(m0) or spec.group_by in ("month", "year"):
            raise ValueError("not comparable")
        d.update(compare_to="same_period_last_year")
    elif key == "documents":
        d.update(mode="list", metrics=[], group_by="none", limit=20)
        if spec.person is None:
            raise ValueError("needs a person")
    elif key == "top5":
        d.update(group_by="person", limit=5, order="desc")
    elif key == "last_month":
        d.update(period={"mode": "preset", "preset": "last_month"})
        if spec.period.mode == "preset" and spec.period.preset == "last_month":
            raise ValueError("already last month")
        if spec.group_by in ("month", "year"):
            d.update(group_by="none")
    elif key == "percentages":
        if m0 is None or METRICS[m0].kind not in ("count", "sum"):
            raise ValueError("first metric is not additive")
        d.update(show_share=True, order="desc")
    elif key == "who_most":
        if m0 not in PAID or m0 == "distinct_recipients":
            raise ValueError("needs a paid metric")
        d.update(group_by="person", include_top_ties=True, order="desc", person=None, people=[], metrics=[m0])
    elif key == "total_paid":
        d.update(metrics=["paid_aed"], group_by="none")
    elif key == "avg_gap":
        d.update(metrics=["avg_gap_days"], group_by="none")
    else:
        raise ValueError(f"unknown suggestion {key!r}")
    if d["group_by"] in ("month", "year") and spec.group_by not in ("month", "year"):
        d["person"] = spec.person.model_dump(mode="json") if spec.person else None
    return QuerySpec.model_validate(d)


def build(spec: QuerySpec):
    """[{"label", "question"}] for an answered spec."""
    return [{"label": TEXT[k][0], "question": TEXT[k][1]} for k in applicable(spec)]
