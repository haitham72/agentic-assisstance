"""QuerySpec v1 -> SQLAlchemy Core SELECT over v_exec_assistance -> rows.

Every SQL statement in the app comes from here. Columns come from the allowlisted
`A` table and the metric registry; every value is a bound parameter.
"""
from datetime import date
from typing import NamedTuple, Optional, Union

from sqlalchemy import Float, Integer, and_, case, cast, distinct, exists, func, or_, select, true
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

from app import dates
from app.db import AS_OF, ro_engine
from app.metrics import A, GAP_KINDS, METRICS, MONTH_OF, RT, YEAR_OF
from app.schema import QuerySpec

LIST_COLUMNS = ["reference", "requested_date", "decided_date", "paid_date", "category",
                "subcategory", "status", "requested_amount", "approved_amount",
                "paid_amount", "refunded_amount"]


class Result(NamedTuple):
    sql_text: str
    params: dict
    columns: list
    rows: list
    truncated: bool


class day_diff(FunctionElement):
    """Calendar days from the second date to the first."""
    type = Integer()
    inherit_cache = True


class round2(FunctionElement):
    """Round to 2 decimals."""
    type = Float()
    inherit_cache = True


@compiles(day_diff)
def _day_diff(element, compiler, **kw):
    a, b = (compiler.process(c, **kw) for c in element.clauses)
    return f"julianday({a}) - julianday({b})"


@compiles(day_diff, "postgresql")
def _day_diff_pg(element, compiler, **kw):
    a, b = (compiler.process(c, **kw) for c in element.clauses)
    return f"(CAST({a} AS DATE) - CAST({b} AS DATE))"


@compiles(round2)
def _round2(element, compiler, **kw):
    return f"round({compiler.process(element.clauses, **kw)}, 2)"


@compiles(round2, "postgresql")
def _round2_pg(element, compiler, **kw):
    return f"round(CAST({compiler.process(element.clauses, **kw)} AS NUMERIC), 2)"


def _period(col, start, end):
    conds = []
    if start is not None:
        conds.append(col >= start.isoformat())
    if end is not None:
        conds.append(col < end.isoformat())
    return and_(*conds) if conds else true()


def _base_where(spec, person_id, src):
    conds = []
    if (spec.person is not None or spec.people) and person_id is None:
        raise ValueError("spec.person/people is set but no resolved person_id was given")
    if isinstance(person_id, (list, tuple)):          # spec.people: the resolved ids, one per named person
        conds.append(src.c.person_id.in_(list(person_id)))
    elif person_id is not None:
        conds.append(src.c.person_id == person_id)
    for name in ("category", "subcategory", "status", "nationality", "gender"):
        v = getattr(spec.filters, name)
        if isinstance(v, list):
            conds.append(src.c[name].in_(v))
        elif v is not None:
            conds.append(src.c[name] == v)
    for i, tag in enumerate(spec.filters.tags):     # request must carry every listed tag
        rt = RT.alias(f"tag_filter_{i}")           # aliased: group_by tag joins RT itself
        conds.append(exists().where(and_(rt.c.request_id == src.c.assistance_id, rt.c.tag == tag)))
    return conds


def _with_gaps(spec, person_id, start, end):
    """CTE of v_exec_assistance rows plus gap_days (days since the same person's previous
    paid grant inside the period; NULL for the first grant and for rows outside)."""
    eligible = and_(A.c.is_paid == 1, _period(A.c.paid_date, start, end))
    elig_flag = case((eligible, 1), else_=0)
    prev = func.lag(A.c.paid_date).over(partition_by=[A.c.person_id, elig_flag],
                                        order_by=[A.c.paid_date, A.c.reference])
    gap = case((eligible, day_diff(A.c.paid_date, prev)), else_=None)
    stmt = select(*A.c, gap.label("gap_days"))
    where = _base_where(spec, person_id, A)
    if where:
        stmt = stmt.where(and_(*where))
    return stmt.cte("a")


def _metric_expr(m, src, start, end):
    if m.kind in GAP_KINDS:      # the period was applied when gap_days was built
        fn = {"gap_avg": func.avg, "gap_min": func.min, "gap_max": func.max}[m.kind]
        e = fn(src.c.gap_days)
        return round2(e) if m.kind == "gap_avg" else e
    cond = m.where(src) if m.where else true()
    if m.uses_period:
        cond = and_(cond, _period(src.c[m.date], start, end))
    if m.kind == "ratio_pct":    # 100 * numerator / denominator, NULL when the denominator is 0
        den = m.den_where(src)
        if m.uses_period:
            den = and_(den, _period(src.c[m.date], start, end))
        return round2(100.0 * func.count().filter(cond) / func.nullif(func.count().filter(den), 0))
    if m.kind in ("date_min", "date_max"):        # NULL when no rows
        return (func.min if m.kind == "date_min" else func.max)(src.c[m.value]).filter(cond)
    if m.kind == "count":
        return func.count().filter(cond)
    if m.kind == "count_distinct":
        return func.count(distinct(src.c[m.value])).filter(cond)
    agg = func.sum if m.kind == "sum" else func.max
    return func.coalesce(agg(src.c[m.value]).filter(cond), 0)


def _total(spec, person_id, metric, start, end):
    """The share's denominator: `metric` over everything that matches spec.whole(), as a scalar subquery."""
    whole = spec.whole()
    src = A.alias("whole")
    pid = None if "person" in spec.share_part() else person_id
    stmt = select(_metric_expr(metric, src, start, end)).select_from(src)
    where = _base_where(whole, pid, src)
    if where:
        stmt = stmt.where(and_(*where))
    return stmt.correlate(None).scalar_subquery()


def _contributes(m, src, start, end):
    """True-count of rows feeding a metric (used to drop empty groups)."""
    if m.kind in GAP_KINDS:
        return func.count(src.c.gap_days)
    cond = m.den_where(src) if m.kind == "ratio_pct" else (m.where(src) if m.where else true())
    if m.uses_period:
        cond = and_(cond, _period(src.c[m.date], start, end))
    return func.count().filter(cond)


def build(spec: QuerySpec, person_id: Optional[Union[str, list[str]]] = None, as_of_date: Optional[date] = None):
    """Return (statement, columns, limit)."""
    as_of_date = as_of_date or date.fromisoformat(AS_OF[:10])
    if isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)
    start, end, _ = dates.resolve(spec.period, as_of_date)

    if spec.mode == "list":
        stmt = select(*[A.c[c] for c in LIST_COLUMNS])
        where = _base_where(spec, person_id, A) + [_period(A.c.requested_date, start, end)]
        stmt = stmt.where(and_(*where)).order_by(A.c.requested_date.desc(), A.c.reference.desc())
        return stmt.limit(spec.limit + 1), list(LIST_COLUMNS), spec.limit

    if spec.mode == "gaps":     # a person's paid dates with days since the previous paid grant
        src = _with_gaps(spec, person_id, start, end)
        stmt = (select(src.c.paid_date, cast(src.c.gap_days, Integer).label("gap_days"))
                .where(and_(src.c.is_paid == 1, _period(src.c.paid_date, start, end)))
                .order_by(src.c.paid_date, src.c.reference))
        return stmt.limit(spec.limit + 1), ["paid_date", "gap_days"], spec.limit

    metrics = [METRICS[n] for n in spec.metrics]
    if any(METRICS[n].kind in GAP_KINDS for n in list(spec.metrics) + [h.metric for h in spec.having]):
        src = _with_gaps(spec, person_id, start, end)
        where = []
    else:
        src = A
        where = _base_where(spec, person_id, A)

    key_cols, key_names = [], []
    first = metrics[0]
    if spec.group_by == "person":
        key_cols = [src.c.person_reference, src.c.name_en]
        group_cols = [src.c.person_id] + key_cols
    else:
        if spec.group_by in ("category", "subcategory"):
            key_cols = [src.c[spec.group_by]]
        elif spec.group_by == "tag":       # a request counts once per tag it carries
            key_cols = [RT.c.tag]
        elif spec.group_by == "month":
            key_cols = [src.c[MONTH_OF[first.date]]]
        elif spec.group_by == "year":
            key_cols = [src.c[YEAR_OF[first.date]]]
        group_cols = list(key_cols)
    key_names = [c.name for c in key_cols]
    if spec.group_by in ("month", "year"):
        key_names = [spec.group_by]

    exprs = [_metric_expr(m, src, start, end).label(m.name) for m in metrics]
    columns = key_names + [m.name for m in metrics]
    if spec.is_share():   # first metric divided by the same metric over the whole (the query without its part)
        total = _total(spec, person_id, first, start, end)
        if not group_cols:
            exprs.append(total.label("total"))
            columns.append("total")
        exprs.append(round2(100.0 * exprs[0].element / func.nullif(total, 0)).label("pct_of_total"))
        columns.append("pct_of_total")
    prev = None
    if spec.compare_to:
        pstart, pend, _ = dates.comparison_window(spec.period, as_of_date, spec.compare_to)
        prev = (pstart, pend)
        for m in metrics:
            cur = _metric_expr(m, src, start, end)
            old = _metric_expr(m, src, pstart, pend)
            diff = cur - old
            pct = case((old == 0, None), else_=round2(100.0 * (cur - old) / func.nullif(old, 0)))
            exprs += [old.label(f"{m.name}_previous"), diff.label(f"{m.name}_difference"),
                      pct.label(f"{m.name}_pct_change")]
            columns += [f"{m.name}_previous", f"{m.name}_difference", f"{m.name}_pct_change"]
    labeled_keys = [c.label(n) for c, n in zip(key_cols, key_names)]
    stmt = select(*labeled_keys, *exprs).select_from(
        src.join(RT, RT.c.request_id == src.c.assistance_id) if spec.group_by == "tag" else src)
    if where:
        stmt = stmt.where(and_(*where))
    if spec.group_by == "tag" and "tags" in spec.share_part():
        stmt = stmt.where(RT.c.tag.in_(spec.filters.tags))
    if not group_cols:
        return stmt, columns, spec.limit

    stmt = stmt.group_by(*group_cols)
    if spec.group_by in ("month", "year"):
        stmt = stmt.where(key_cols[0].is_not(None))
    # drop groups where no row feeds any metric (e.g. a person with no paid grants in the period)
    windows = [(start, end)] + ([prev] if prev else [])
    stmt = stmt.having(or_(*[_contributes(m, src, a, b) > 0 for m in metrics for a, b in windows]))
    for h in spec.having:       # thresholds on grouped metrics; NULL never passes
        e = _metric_expr(METRICS[h.metric], src, start, end)
        stmt = stmt.having({"gt": e > h.value, "gte": e >= h.value, "lt": e < h.value,
                            "lte": e <= h.value, "eq": e == h.value}[h.op])

    first_col = exprs[0]
    desc = (spec.order or "desc") == "desc"
    tie = [n for n in key_names]
    if spec.include_top_ties:
        g = stmt.cte("g")
        top = select(func.max(g.c[first.name]) if desc else func.min(g.c[first.name])).scalar_subquery()
        stmt = select(*g.c).where(g.c[first.name] == top).order_by(*[g.c[n] for n in tie])
    else:
        if spec.order is None and spec.group_by in ("month", "year"):
            stmt = stmt.order_by(*key_cols)
        else:
            ordered = first_col.desc() if desc else first_col.asc()
            stmt = stmt.order_by(ordered.nulls_last(), *key_cols)
    return stmt.limit(spec.limit + 1), columns, spec.limit


def run(spec: QuerySpec, person_id: Optional[Union[str, list[str]]] = None, as_of_date=None, engine=None) -> Result:
    """Compile and execute one QuerySpec. person_id is the already-resolved person."""
    stmt, columns, limit = build(spec, person_id, as_of_date)
    engine = engine or ro_engine()
    compiled = stmt.compile(dialect=engine.dialect)
    with engine.connect() as conn:
        rows = [list(r) for r in conn.execute(stmt)]
    return Result(str(compiled), dict(compiled.params), columns, rows[:limit], len(rows) > limit)


# ---------- evidence: the request records behind an answer (deterministic, no LLM) ----------
from sqlalchemy import column, table  # noqa: E402
from sqlalchemy import Text as _Text  # noqa: E402

ATTACHMENTS = table("attachments", column("request_id", _Text), column("kind", _Text),
                    column("path", _Text), column("caption", _Text))
EVIDENCE_LIMIT = 20


def build_evidence(spec: QuerySpec, person_id: Optional[Union[str, list[str]]] = None, as_of_date=None):
    """SELECT of the request records behind the answer, newest first, with total_records in one
    column (count(*) over ()). Same person, period and filters as the answer. None when the
    answer is not about individual requests (grouped results: the rows are the evidence)."""
    if spec.mode == "unsupported" or (spec.mode == "aggregate" and spec.group_by != "none"):
        return None
    as_of_date = as_of_date or date.fromisoformat(AS_OF[:10])
    if isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)
    start, end, _ = dates.resolve(spec.period, as_of_date)
    where = _base_where(spec, person_id, A)
    if spec.mode == "list":
        where.append(_period(A.c.requested_date, start, end))
    elif spec.mode == "gaps":
        where += [A.c.is_paid == 1, _period(A.c.paid_date, start, end)]
    else:                                   # records feeding the first metric, in its own window
        m = METRICS[spec.metrics[0]]
        if m.kind in GAP_KINDS:
            cond = A.c.is_paid == 1
        elif m.kind == "ratio_pct":
            cond = m.den_where(A)
        else:
            cond = m.where(A) if m.where else true()
        if m.uses_period:
            cond = and_(cond, _period(A.c[m.date], start, end))
        where.append(cond)
    cols = [A.c.assistance_id, A.c.reference, A.c.person_reference, A.c.name_en, A.c.name_ar, A.c.requested_date,
            A.c.category, A.c.subcategory, A.c.requested_amount, A.c.approved_amount, A.c.paid_amount,
            A.c.status, A.c.paid_date, A.c.payment_voucher, func.count().over().label("total_records")]
    return (select(*cols).where(and_(*where))
            .order_by(A.c.requested_date.desc(), A.c.reference.desc()).limit(EVIDENCE_LIMIT))


def run_evidence(spec, person_id=None, as_of_date=None, engine=None):
    """Return {"total_records", "records"} or None. Counted as evidence_calls, not in the 2-call cap."""
    stmt = build_evidence(spec, person_id, as_of_date)
    if stmt is None:
        return None
    eng = engine or ro_engine()
    with eng.connect() as conn:
        rows = [r._mapping for r in conn.execute(stmt)]
        ids = [r["assistance_id"] for r in rows]
        att = {}
        if ids:
            for r in conn.execute(select(ATTACHMENTS).where(ATTACHMENTS.c.request_id.in_(ids))):
                att.setdefault(r.request_id, []).append({"kind": r.kind, "path": r.path, "caption": r.caption})
    return {"total_records": rows[0]["total_records"] if rows else 0,
            "records": [{"reference": r["reference"], "person_reference": r["person_reference"],
                         "name_en": r["name_en"], "name_ar": r["name_ar"], "created": r["requested_date"],
                         "category": r["category"], "subcategory": r["subcategory"],
                         "requested_aed": r["requested_amount"], "approved_aed": r["approved_amount"],
                         "paid_aed": r["paid_amount"], "status": r["status"], "paid_date": r["paid_date"],
                         "payment_voucher": r["payment_voucher"], "attachments": att.get(r["assistance_id"], [])}
                        for r in rows]}
