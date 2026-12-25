"""QuerySpec v1 (Pydantic, extra='forbid'). The LLM fills this in; it never writes SQL."""
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

from app.dates import DateRange
from app.case_truth import TAGS
from app.metrics import DATE_KINDS, GAP_KINDS, METRICS

MetricName = Literal[tuple(METRICS)]
Category = Literal["cash", "medical", "office"]
Subcategory = Literal[
    "family_support", "rent", "school_fees", "debt", "emergency",
    "treatment", "medication", "surgery", "rehabilitation",
    "equipment", "small_business_supplies", "training", "workspace"]
Tag = Literal[tuple(TAGS)]
Status = Literal["pending", "on_hold", "approved", "paid", "rejected", "cancelled"]
ShareOf = Literal["category", "subcategory", "status", "gender", "nationality", "tags", "person"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PersonRef(_Strict):
    reference: StrictStr = Field(pattern=r"^P\d{3}$")


class PersonEid(_Strict):
    emirates_id: StrictStr = Field(pattern=r"^784-\d{4}-\d{7}-\d$")


class PersonName(_Strict):
    name: StrictStr = Field(min_length=1, max_length=100)


class Filters(_Strict):
    category: Optional[Union[Category, list[Category]]] = None            # one value or a list (= any of them)
    subcategory: Optional[Union[Subcategory, list[Subcategory]]] = None
    status: Optional[Status] = None
    nationality: Optional[StrictStr] = Field(default=None, max_length=40)   # stored/filterable; never in a score
    gender: Optional[Literal["male", "female"]] = None
    tags: list[Tag] = Field(default_factory=list, max_length=3)    # the request must have ALL of these tags

    @model_validator(mode="after")
    def _one_value_lists(self):
        for name in ("category", "subcategory"):
            v = getattr(self, name)
            if isinstance(v, list):
                v = list(dict.fromkeys(v))
                setattr(self, name, None if not v else v[0] if len(v) == 1 else v)
        return self


class Having(_Strict):
    metric: MetricName
    op: Literal["gt", "gte", "lt", "lte", "eq"]
    value: Union[StrictInt, StrictFloat]


class QuerySpec(_Strict):
    mode: Literal["aggregate", "list", "gaps", "unsupported"] = "aggregate"
    reason: Optional[StrictStr] = Field(default=None, max_length=200)   # only for mode unsupported
    person: Optional[Union[PersonRef, PersonEid, PersonName]]   # required; null = everyone
    people: list[Union[PersonRef, PersonEid, PersonName]] = Field(default_factory=list, max_length=5)  # 2-5 named people
    metrics: list[MetricName] = Field(max_length=4)   # required; [] only for list mode
    period: DateRange                       # required: no time wording means preset all_time
    filters: Filters = Field(default_factory=Filters)
    group_by: Literal["none", "person", "category", "subcategory", "tag", "month", "year"] = "none"
    # Adds previous / difference / pct_change columns per metric for the comparison window.
    # Grouped results: add a pct_of_total column (first metric's share of the sum over all groups).
    # Keep only groups whose metric passes every clause (SQL HAVING). Needs group_by.
    having: list[Having] = Field(default_factory=list, max_length=4)
    show_share: StrictBool = False
    # A share: these filters are the PART being measured. The whole is the same query without them, so a
    # percentage is never divided by itself. group_by none gives [value, total, pct_of_total].
    share_of: list[ShareOf] = Field(default_factory=list, max_length=4)
    compare_to: Optional[Literal["previous_period", "same_period_last_year"]] = None
    # None: month/year groups are chronological, other groups sort by the first metric desc.
    order: Optional[Literal["desc", "asc"]] = None
    limit: StrictInt = Field(default=50, ge=1, le=200)
    include_top_ties: StrictBool = False

    def filtered(self):
        """Dimensions this spec narrows by."""
        f = self.filters
        dims = [d for d in ("category", "subcategory", "status", "gender", "nationality", "tags") if getattr(f, d)]
        return dims + (["person"] if self.person is not None or self.people else [])

    def share_part(self):
        """The filters that are being measured (empty: a plain breakdown of everything that matches)."""
        dims = set(self.share_of)
        if self.show_share:          # grouped by the thing it is filtered on: that filter is the part
            if self.group_by in ("category", "subcategory", "person") and self.group_by in self.filtered():
                dims.add(self.group_by)
            if self.group_by == "category" and self.filters.subcategory:
                dims.add("subcategory")
        if "category" in dims and self.filters.subcategory:      # narrower than the part: not part of the whole
            dims.add("subcategory")
        return dims

    def is_share(self):
        return self.show_share or bool(self.share_of)

    def whole(self):
        """The same query without the part: what the share is divided by."""
        part = self.share_part()
        cleared = {d: [] if d == "tags" else None for d in part if d != "person"}
        update = {"filters": self.filters.model_copy(update=cleared)}
        if "person" in part:
            update.update(person=None, people=[])
        return self.model_copy(update=update)

    @model_validator(mode="after")
    def _check(self):
        if self.mode == "unsupported":
            if not self.reason:
                raise ValueError("unsupported mode needs a short reason")
            return self
        if self.people:
            if self.person is not None:     # models often fill both; agent._ground_people merges against the question
                self.people = [p for p in self.people if p != self.person]
            elif len(self.people) == 1:               # one name in the list = an ordinary single-person question
                self.person, self.people = self.people[0], []
            elif self.mode == "gaps":
                raise ValueError("gaps mode works for one person only")
        if self.mode == "aggregate":
            if not 1 <= len(self.metrics) <= 4:
                raise ValueError("aggregate mode needs 1 to 4 metrics")
            if len(set(self.metrics)) != len(self.metrics):
                raise ValueError("duplicate metrics")
        elif self.group_by != "none":
            raise ValueError(f"{self.mode} mode does not support group_by")
        if self.mode == "gaps" and self.person is None:
            raise ValueError("gaps mode needs a person")
        if self.having and (self.mode != "aggregate" or self.group_by == "none"):
            raise ValueError("having needs aggregate mode with a group_by")
        if self.having and self.compare_to is not None:
            raise ValueError("having cannot be combined with compare_to")
        self.share_of = [d for d in dict.fromkeys(self.share_of) if d in self.filtered()]
        if self.show_share and self.mode == "aggregate" and self.group_by == "none":
            dims = self.filtered()
            if not dims:
                raise ValueError("show_share needs a group_by, or a filter named in share_of")
            if not self.share_of:        # one narrowing filter (subcategory inside category): it is the part
                if "subcategory" in dims:
                    dims = [d for d in dims if d != "category"]
                if len(dims) == 1:
                    self.share_of = dims
            self.show_share = False
        if self.share_of:
            if self.mode != "aggregate" or self.compare_to is not None:
                raise ValueError("share_of needs aggregate mode without compare_to")
            if METRICS[self.metrics[0]].kind not in ("count", "sum"):
                raise ValueError("share_of needs a count or sum as the first metric")
            if self.group_by == "none":
                self.metrics = self.metrics[:1]
        if self.show_share:
            if self.mode != "aggregate":
                raise ValueError("show_share needs aggregate mode with a group_by")
            if self.compare_to is not None:
                raise ValueError("show_share cannot be combined with compare_to")
            if METRICS[self.metrics[0]].kind not in ("count", "sum"):
                raise ValueError("show_share needs a count or sum as the first metric")
        if self.compare_to is not None:
            if self.mode != "aggregate":
                raise ValueError("compare_to only works in aggregate mode")
            if self.period.mode == "preset" and self.period.preset == "all_time":
                raise ValueError("compare_to needs a bounded period, not all_time")
            if self.group_by in ("month", "year"):
                raise ValueError("compare_to does not work with month/year grouping")
            for m in self.metrics:
                if METRICS[m].kind in GAP_KINDS + DATE_KINDS or not METRICS[m].uses_period:
                    raise ValueError(f"compare_to does not support metric {m}")
        return self
