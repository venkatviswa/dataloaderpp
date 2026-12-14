"""API router, cost estimate and budget check (INT-035, §9.3, ADV-04, BUD-01-05, AC-29).

``recommend`` picks REST sObject Collections for small loads and Bulk API 2.0 for large
ones, or the adapter the user chose, and says why in plain words. ``estimate_cost`` counts
the API requests and Bulk batches a load will use, and ``check_budget`` sets them against
the org's ``/limits`` answer: a warning when less than 20% of an allocation would be left,
a block below 5% or when the load needs more than remains. Everything here sees counts
only, never a record value. The estimate is a planning aid: other integrations share the
same allocations.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, ClassVar, Final, Protocol, Self

from pydantic import AwareDatetime, Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.load_settings import Adapter, AdapterGap, LoadSettings, adapter_gaps
from dataloaderpp.core.models import _Contract

#: Salesforce's guideline: Collections up to about 2,000 records, Bulk 2.0 above (DEC-10).
DEFAULT_THRESHOLD: Final = 2_000
#: Prefix of the router's choices in a plan's settings.
ROUTE_PREFIX: Final = "route."
#: Bulk 2.0 counts one batch for every 10,000 records of a job [S2].
BULK_RECORDS_PER_BATCH: Final = 10_000
#: Requests per Bulk 2.0 job: create, upload, close, status checks and result reads.
BULK_STATUS_CHECKS: Final = 10
BULK_RESULT_READS: Final = 3
BULK_JOB_REQUESTS: Final = 3 + BULK_STATUS_CHECKS + BULK_RESULT_READS
#: Bulk 2.0 ceilings per rolling day [S2], checked against the plan alone.
BULK_DAILY_RECORDS: Final = 150_000_000
BULK_DAILY_BATCHES: Final = 15_000
CEILING_BULK_RECORDS: Final = "Bulk 2.0 records a day"
CEILING_BULK_BATCHES: Final = "Bulk batches a day"
#: ``/limits`` values can lag by up to 5 minutes [S25]; an older read is not trusted at submit.
LIMITS_MAX_AGE: Final = timedelta(minutes=5)

PLANNING_AID: Final = (
    "These figures are a planning aid, not a guarantee: other integrations use the same "
    "daily allocations."
)

Count = Annotated[int, Field(ge=0)]


class Chooser(StrEnum):
    """Who picked the adapter."""

    ROUTER = "router"
    USER = "user"


class Allocation(StrEnum):
    """The ``/limits`` entries the budget check reads (BUD-01)."""

    DAILY_API_REQUESTS = "DailyApiRequests"
    DAILY_BULK_API_BATCHES = "DailyBulkApiBatches"
    DAILY_BULK_V2_QUERY_JOBS = "DailyBulkV2QueryJobs"
    DAILY_BULK_V2_QUERY_FILE_STORAGE_MB = "DailyBulkV2QueryFileStorageMB"


class BudgetState(StrEnum):
    WITHIN = "within"
    WARNING = "warning"
    BLOCKED = "blocked"
    NOT_CHECKED = "not_checked"


_SEVERITY: Final = {
    BudgetState.WITHIN: 0,
    BudgetState.NOT_CHECKED: 1,
    BudgetState.WARNING: 2,
    BudgetState.BLOCKED: 3,
}


# Errors. Messages hold allocation names and counts only.


class RoutingInputError(DataLoaderError):
    code: ClassVar[str] = "routing_input_invalid"


class LimitsUnavailableError(DataLoaderError):
    code: ClassVar[str] = "limits_unavailable"


class LimitsResponseInvalidError(DataLoaderError):
    code: ClassVar[str] = "limits_response_invalid"


class LimitsAccessDeniedError(DataLoaderError):
    code: ClassVar[str] = "limits_access_denied"


class LimitsFetchError(DataLoaderError):
    code: ClassVar[str] = "limits_fetch_failed"


class BudgetBlockedError(DataLoaderError):
    """The plan would leave an allocation below the block line, or needs more than remains."""

    code: ClassVar[str] = "budget_blocked"

    def __init__(self, report: BudgetReport) -> None:
        names = ", ".join(report.blocked_names())
        super().__init__(
            f"This load would use too much of the org's daily allocation ({names}). "
            "Wait for the allocation to recover or make the load smaller."
        )
        self.report = report


class BudgetDroppedError(DataLoaderError):
    """At submit, the allocation had dropped below the block line since approval (BUD-05)."""

    code: ClassVar[str] = "budget_dropped"

    def __init__(self, report: BudgetReport) -> None:
        names = ", ".join(report.blocked_names())
        super().__init__(
            f"The org's daily allocation dropped since this plan was approved ({names}). "
            "The run was stopped; check the budget and approve again."
        )
        self.report = report


# The router.


class Route(_Contract):
    """Which API a load uses and why (ADV-04)."""

    adapter: Adapter
    records: Count
    threshold: Annotated[int, Field(ge=1)]
    chosen_by: Chooser
    reason: str
    trade_off: str
    gaps: tuple[AdapterGap, ...] = ()


_TRADE_OFF: Final = {
    Adapter.COLLECTIONS: (
        "Collections answers record by record at once and honours every load setting, but "
        "uses one API request for every batch of up to 200 records."
    ),
    Adapter.BULK2: (
        "Bulk 2.0 uses few API requests for large loads, but runs in the background and "
        "cannot honour every load setting."
    ),
}


def _reason(records: int, threshold: int, adapter: Adapter, chooser: Chooser) -> str:
    if chooser is Chooser.USER:
        name = "Collections" if adapter is Adapter.COLLECTIONS else "Bulk 2.0"
        return f"You chose {name} for {records:,} records (the router's line is {threshold:,})."
    if adapter is Adapter.COLLECTIONS:
        return f"{records:,} records is at or below {threshold:,}, so Collections."
    return f"{records:,} records is above {threshold:,}, so Bulk 2.0."


def recommend(
    records: int,
    object_name: str,
    settings: LoadSettings,
    *,
    threshold: int = DEFAULT_THRESHOLD,
    preferred: Adapter | None = None,
) -> Route:
    """Collections up to ``threshold`` records, Bulk 2.0 above it, or ``preferred``."""
    if records < 0:
        raise RoutingInputError("A record count cannot be negative.")
    if threshold < 1:
        raise RoutingInputError("The router's threshold must be at least 1 record.")
    if preferred is not None:
        adapter, chooser = Adapter(preferred), Chooser.USER
    else:
        adapter = Adapter.COLLECTIONS if records <= threshold else Adapter.BULK2
        chooser = Chooser.ROUTER
    return Route(
        adapter=adapter,
        records=records,
        threshold=threshold,
        chosen_by=chooser,
        reason=_reason(records, threshold, adapter, chooser),
        trade_off=_TRADE_OFF[adapter],
        gaps=adapter_gaps(settings, adapter, object_name),
    )


def route_settings(route: Route) -> tuple[tuple[str, str], ...]:
    """The route as plan settings, so the plan hash binds the adapter."""
    return (
        (ROUTE_PREFIX + "adapter", route.adapter.value),
        (ROUTE_PREFIX + "chosen_by", route.chosen_by.value),
        (ROUTE_PREFIX + "threshold", str(route.threshold)),
    )


# Limits.


class LimitValue(_Contract):
    maximum: Count
    remaining: Count


class OrgLimits(_Contract):
    """The allocations ``/limits`` reported, and when they were read."""

    values: dict[Allocation, LimitValue]
    read_at: AwareDatetime

    def get(self, allocation: Allocation) -> LimitValue | None:
        return self.values.get(allocation)


class LimitsSource(Protocol):
    """Reads the org's current ``/limits`` (the connector's ``LimitsClient``)."""

    def read_limits(self) -> OrgLimits: ...


# The estimate.


class CostEstimate(_Contract):
    """What a load uses of the daily allocations (BUD-02)."""

    adapter: Adapter
    records: Count
    api_requests: Count
    bulk_jobs: Count = 0
    bulk_batches: Count = 0
    bulk_records: Count = 0


def _ceil(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def _job_sizes(
    route: Route, settings: LoadSettings, bulk_jobs: Sequence[int] | None
) -> tuple[int, ...]:
    if bulk_jobs is None:
        per_job = settings.bulk_records_per_job
        whole, rest = divmod(route.records, per_job)
        return (per_job,) * whole + ((rest,) if rest else ())
    sizes = tuple(bulk_jobs)
    if any(size < 1 for size in sizes) or sum(sizes) != route.records:
        raise RoutingInputError(
            "Bulk job sizes must each be at least 1 and add up to the load's record count."
        )
    return sizes


def estimate_cost(
    route: Route,
    settings: LoadSettings,
    *,
    extra_requests: int = 0,
    bulk_jobs: Sequence[int] | None = None,
) -> CostEstimate:
    """Requests and Bulk batches for ``route``; ``extra_requests`` covers known extra calls."""
    if extra_requests < 0:
        raise RoutingInputError("Extra requests cannot be negative.")
    if route.adapter is Adapter.COLLECTIONS:
        if bulk_jobs is not None:
            raise RoutingInputError("Bulk job sizes apply to Bulk 2.0 only.")
        requests = _ceil(route.records, settings.collections_batch_size)
        return CostEstimate(
            adapter=route.adapter,
            records=route.records,
            api_requests=requests + extra_requests,
        )
    sizes = _job_sizes(route, settings, bulk_jobs)
    return CostEstimate(
        adapter=route.adapter,
        records=route.records,
        api_requests=len(sizes) * BULK_JOB_REQUESTS + extra_requests,
        bulk_jobs=len(sizes),
        bulk_batches=sum(_ceil(size, BULK_RECORDS_PER_BATCH) for size in sizes),
        bulk_records=route.records,
    )


# The budget check.


class BudgetPolicy(_Contract):
    """Warn below ``warn_below_percent`` of the maximum left after the plan; block below
    ``block_below_percent`` (DEC-13)."""

    warn_below_percent: Annotated[int, Field(ge=0, le=100)] = 20
    block_below_percent: Annotated[int, Field(ge=0, le=100)] = 5

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.block_below_percent > self.warn_below_percent:
            raise ValueError("the block line must be at or below the warning line")
        return self


class BudgetLine(_Contract):
    """One allocation or ceiling: what the plan needs and what that leaves."""

    name: str
    needed: Count
    maximum: Count | None
    remaining: Count | None
    left_after: int | None
    state: BudgetState


class BudgetReport(_Contract):
    lines: tuple[BudgetLine, ...]
    limits: OrgLimits | None = None

    @property
    def state(self) -> BudgetState:
        return max((line.state for line in self.lines), key=_SEVERITY.__getitem__)

    def blocked_names(self) -> tuple[str, ...]:
        return tuple(line.name for line in self.lines if line.state is BudgetState.BLOCKED)

    def summary_lines(self) -> tuple[str, ...]:
        rows = []
        for line in self.lines:
            if line.remaining is None:
                limit = f" of {line.maximum:,}" if line.maximum is not None else ""
                rows.append(f"{line.name}: needs {line.needed:,}{limit} ({line.state.value}).")
            else:
                rows.append(
                    f"{line.name}: needs {line.needed:,}, {line.remaining:,} of "
                    f"{line.maximum:,} left now, {line.left_after:,} after ({line.state.value})."
                )
        return (*rows, PLANNING_AID)


def _org_line(
    allocation: Allocation, needed: int, limits: OrgLimits | None, policy: BudgetPolicy
) -> BudgetLine:
    value = limits.get(allocation) if limits is not None else None
    if value is None:
        return BudgetLine(
            name=allocation.value,
            needed=needed,
            maximum=None,
            remaining=None,
            left_after=None,
            state=BudgetState.NOT_CHECKED,
        )
    left = value.remaining - needed
    if left < 0 or left * 100 < policy.block_below_percent * value.maximum:
        state = BudgetState.BLOCKED
    elif left * 100 < policy.warn_below_percent * value.maximum:
        state = BudgetState.WARNING
    else:
        state = BudgetState.WITHIN
    if value.maximum == 0 and needed > 0:
        state = BudgetState.BLOCKED
    return BudgetLine(
        name=allocation.value,
        needed=needed,
        maximum=value.maximum,
        remaining=value.remaining,
        left_after=left,
        state=state,
    )


def _ceiling_line(name: str, needed: int, ceiling: int) -> BudgetLine:
    return BudgetLine(
        name=name,
        needed=needed,
        maximum=ceiling,
        remaining=None,
        left_after=None,
        state=BudgetState.BLOCKED if needed > ceiling else BudgetState.WITHIN,
    )


def check_budget(
    estimate: CostEstimate, limits: OrgLimits | None, policy: BudgetPolicy | None = None
) -> BudgetReport:
    """Set ``estimate`` against ``limits``; with no limits (offline) nothing is checked."""
    rules = policy if policy is not None else BudgetPolicy()
    lines = [_org_line(Allocation.DAILY_API_REQUESTS, estimate.api_requests, limits, rules)]
    if estimate.adapter is Adapter.BULK2:
        batches = _org_line(Allocation.DAILY_BULK_API_BATCHES, estimate.bulk_batches, limits, rules)
        lines.append(batches)
        lines.append(_ceiling_line(CEILING_BULK_RECORDS, estimate.bulk_records, BULK_DAILY_RECORDS))
        if batches.state is BudgetState.NOT_CHECKED:
            lines.append(
                _ceiling_line(CEILING_BULK_BATCHES, estimate.bulk_batches, BULK_DAILY_BATCHES)
            )
    return BudgetReport(lines=tuple(lines), limits=limits)


def recheck_budget(
    estimate: CostEstimate,
    limits: OrgLimits,
    policy: BudgetPolicy | None = None,
    *,
    now: datetime,
    max_age: timedelta = LIMITS_MAX_AGE,
) -> BudgetReport:
    """The check at submit on a fresh read; raises ``BudgetDroppedError`` when it blocks."""
    if now - limits.read_at > max_age:
        raise LimitsUnavailableError(
            "The org's limits were read more than 5 minutes ago; read them again before submitting."
        )
    report = check_budget(estimate, limits, policy)
    if report.state is BudgetState.BLOCKED:
        raise BudgetDroppedError(report)
    return report


__all__ = [
    "BULK_DAILY_BATCHES",
    "BULK_DAILY_RECORDS",
    "BULK_JOB_REQUESTS",
    "BULK_RECORDS_PER_BATCH",
    "CEILING_BULK_BATCHES",
    "CEILING_BULK_RECORDS",
    "DEFAULT_THRESHOLD",
    "LIMITS_MAX_AGE",
    "ROUTE_PREFIX",
    "Allocation",
    "BudgetBlockedError",
    "BudgetDroppedError",
    "BudgetLine",
    "BudgetPolicy",
    "BudgetReport",
    "BudgetState",
    "Chooser",
    "CostEstimate",
    "LimitValue",
    "LimitsAccessDeniedError",
    "LimitsFetchError",
    "LimitsResponseInvalidError",
    "LimitsSource",
    "LimitsUnavailableError",
    "OrgLimits",
    "Route",
    "RoutingInputError",
    "check_budget",
    "estimate_cost",
    "recheck_budget",
    "recommend",
    "route_settings",
]
