"""Which visual to show: chosen by Python from the QuerySpec's shape, never by the LLM.

kpi (single value) / bar (group by person, category, subcategory; donut when show_share) /
line (group by month or year) / timeline (list or gaps mode) / table (anything else).
"""
from app.metrics import LABELS, METRICS, unit

_COUNT_UNITS = {"paid_count": "grants", "distinct_recipients": "people", "distinct_people": "people"}


def unit_label(metric):
    u = unit(metric)
    if u == "aed":
        return "AED"
    if u == "count":
        return _COUNT_UNITS.get(metric, "requests")
    return {"days": "days", "pct": "%", "date": "date"}[u]


def _subtitle(period):
    if period.get("start") is None:
        return "All time"
    from datetime import date, timedelta
    last = date.fromisoformat(period["end_exclusive"]) - timedelta(days=1)
    return f"{period['start']} – {last.isoformat()}"


def make_block(spec, res, period):
    """res: compiler.Result. period: the resolved_period dict from the steps."""
    cols, rows = res.columns, res.rows
    sub = _subtitle(period)
    if spec.mode == "list":
        items = [{"date": d["requested_date"], "label": f"{d['reference']} · {d['category']}/{d['subcategory']}",
                  "amount": d["paid_amount"] or d["requested_amount"], "status": d["status"]}
                 for d in (dict(zip(cols, r)) for r in rows)]
        return {"kind": "timeline", "title": "Requests", "subtitle": sub, "payload": {"items": items}}
    if spec.mode == "gaps":
        items = [{"date": d, "label": "first grant in the period" if g is None else f"{g} days after the previous grant",
                  "amount": None, "status": "paid"} for d, g in rows]
        return {"kind": "timeline", "title": "Paid grants and gaps", "subtitle": sub, "payload": {"items": items}}
    names = list(spec.metrics)
    first = names[0]
    title = LABELS[first].capitalize()
    if spec.group_by == "none" and spec.share_of:
        d = dict(zip(cols, rows[0]))
        sec = [{"label": title, "value": d[first], "unit": unit_label(first)},
               {"label": "Total", "value": d["total"], "unit": unit_label(first)}]
        return {"kind": "kpi", "title": f"Share of {LABELS[first]}", "subtitle": sub,
                "payload": {"value": d["pct_of_total"], "unit": "%", "secondary": sec}}
    if spec.group_by == "none" and not spec.compare_to:
        row = rows[0]
        secondary = [{"label": LABELS[m].capitalize(), "value": v, "unit": unit_label(m)}
                     for m, v in zip(names[1:], row[1:])]
        return {"kind": "kpi", "title": title, "subtitle": sub,
                "payload": {"value": row[0], "unit": unit_label(first), "secondary": secondary}}
    if spec.group_by == "none":     # compare_to: current value, previous, difference, percent change
        d = dict(zip(cols, rows[0]))
        sec = [{"label": "Previous", "value": d[f"{first}_previous"], "unit": unit_label(first)},
               {"label": "Difference", "value": d[f"{first}_difference"], "unit": unit_label(first)},
               {"label": "Change", "value": d[f"{first}_pct_change"], "unit": "%"}]
        return {"kind": "kpi", "title": title, "subtitle": sub,
                "payload": {"value": d[first], "unit": unit_label(first), "secondary": sec}}
    if spec.group_by in ("person", "category", "subcategory", "tag") and not spec.compare_to and not spec.having:
        labels = [f"{r[1]} ({r[0]})" if spec.group_by == "person" else str(r[0]) for r in rows]
        vi = cols.index(first)
        kind = "donut" if spec.show_share else "bar"
        return {"kind": kind, "title": title, "subtitle": sub,
                "payload": {"labels": labels, "values": [r[vi] for r in rows], "unit": unit_label(first)}}
    if spec.group_by in ("month", "year") and not spec.compare_to:
        ki = cols.index(spec.group_by)
        series = [{"name": LABELS[m].capitalize(), "values": [r[cols.index(m)] for r in rows]} for m in names]
        return {"kind": "line", "title": title, "subtitle": sub,
                "payload": {"x": [r[ki] for r in rows], "series": series, "unit": unit_label(first)}}
    return {"kind": "table", "title": title, "subtitle": sub, "payload": {"columns": cols, "rows": rows}}
