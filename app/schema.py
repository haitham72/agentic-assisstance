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
    compare_to: Optional[Literal["previous_period", "same_period_last_year"]] = None
    # None: month/year groups are chronological, other groups sort by the first metric desc.
    order: Optional[Literal["desc", "asc"]] = None
    limit: StrictInt = Field(default=50, ge=1, le=200)
    include_top_ties: StrictBool = False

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
        if self.show_share:
            if self.mode != "aggregate" or self.group_by == "none":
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
