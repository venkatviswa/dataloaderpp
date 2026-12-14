"""INT-035: the routing service assesses a load and re-checks the budget at submit (AC-29)."""

import datetime as dt
import io
import json
import logging

import pytest

from dataloaderpp.application.routing import Assessment, RoutingService
from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.routing import (
    Allocation,
    BudgetBlockedError,
    BudgetDroppedError,
    BudgetPolicy,
    BudgetState,
    Chooser,
    LimitsFetchError,
    LimitsUnavailableError,
    LimitValue,
    OrgLimits,
)

NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)


class FakeLimits:
    """A ``LimitsSource`` that hands out prepared reads in turn."""

    def __init__(self, *remaining: int, maximum: int = 1_000) -> None:
        self.remaining = list(remaining)
        self.maximum = maximum
        self.reads = 0

    def read_limits(self) -> OrgLimits:
        left = self.remaining[min(self.reads, len(self.remaining) - 1)]
        self.reads += 1
        return OrgLimits(
            values={
                Allocation.DAILY_API_REQUESTS: LimitValue(maximum=self.maximum, remaining=left),
                Allocation.DAILY_BULK_API_BATCHES: LimitValue(maximum=15_000, remaining=15_000),
            },
            read_at=NOW,
        )


class FailingLimits:
    def read_limits(self) -> OrgLimits:
        raise LimitsFetchError("Salesforce answered the limits request with HTTP 503.")


def _service(source: object | None, **kwargs: object) -> RoutingService:
    return RoutingService(source, clock=lambda: NOW, **kwargs)  # type: ignore[arg-type]


def test_offline_assessment_is_not_checked_and_not_refused() -> None:
    service = _service(None)
    assessment = service.assess(150, "Account", LoadSettings())
    assert isinstance(assessment, Assessment)
    assert assessment.route.adapter is Adapter.COLLECTIONS
    assert assessment.estimate.api_requests == 1
    assert assessment.budget.state is BudgetState.NOT_CHECKED
    service.require_within_budget(assessment)


def test_connected_assessment_within() -> None:
    source = FakeLimits(900)
    assessment = _service(source).assess(2_000, "Account", LoadSettings(), extra_requests=2)
    assert source.reads == 1
    assert assessment.estimate.api_requests == 12
    assert assessment.budget.state is BudgetState.WITHIN
    assert assessment.budget.limits is not None
    _service(source).require_within_budget(assessment)


def test_connected_assessment_warning_is_allowed() -> None:
    service = _service(FakeLimits(150))
    assessment = service.assess(200, "Account", LoadSettings())
    assert assessment.budget.state is BudgetState.WARNING
    service.require_within_budget(assessment)


def test_blocked_plan_is_refused() -> None:
    service = _service(FakeLimits(40))
    assessment = service.assess(200, "Account", LoadSettings())
    assert assessment.budget.state is BudgetState.BLOCKED
    with pytest.raises(BudgetBlockedError):
        service.require_within_budget(assessment)


def test_policy_is_the_service_s() -> None:
    service = _service(FakeLimits(150), policy=BudgetPolicy(warn_below_percent=10))
    assert service.assess(200, "Account", LoadSettings()).budget.state is BudgetState.WITHIN


def test_threshold_and_user_choice_reach_the_router() -> None:
    service = _service(None, threshold=100)
    assert service.assess(101, "Account", LoadSettings()).route.adapter is Adapter.BULK2
    chosen = service.assess(101, "Account", LoadSettings(), preferred=Adapter.COLLECTIONS)
    assert chosen.route.chosen_by is Chooser.USER
    jobs = service.assess(30_000, "Account", LoadSettings(), bulk_jobs=(20_000, 10_000))
    assert jobs.estimate.bulk_jobs == 2


def test_drop_between_approval_and_submit_stops_the_run() -> None:
    source = FakeLimits(900, 30)
    service = _service(source)
    assessment = service.assess(2_000, "Account", LoadSettings())
    service.require_within_budget(assessment)
    with pytest.raises(BudgetDroppedError):
        service.recheck(assessment)
    assert source.reads == 2


def test_recheck_reads_afresh_and_passes() -> None:
    source = FakeLimits(900, 800)
    service = _service(source)
    assessment = service.assess(2_000, "Account", LoadSettings())
    report = service.recheck(assessment)
    assert report.state is BudgetState.WITHIN
    assert report.limits is not None
    assert report.limits.values[Allocation.DAILY_API_REQUESTS].remaining == 800


def test_recheck_needs_a_connected_source() -> None:
    service = _service(None)
    assessment = service.assess(10, "Account", LoadSettings())
    with pytest.raises(LimitsUnavailableError):
        service.recheck(assessment)


def test_a_failed_read_is_not_taken_as_within() -> None:
    with pytest.raises(LimitsFetchError):
        _service(FailingLimits()).assess(10, "Account", LoadSettings())


def test_log_carries_counts_and_states_only() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.routing")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        service = RoutingService(FakeLimits(900, 20), clock=lambda: NOW)
        assessment = service.assess(2_000, "Synthetic_Widget__c", LoadSettings())
        with pytest.raises(BudgetDroppedError):
            service.recheck(assessment)
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    assert "Synthetic_Widget__c" not in text
    lines = [json.loads(line) for line in text.splitlines()]
    events = [line["event"] for line in lines]
    assert events == ["routing.assessed", "routing.budget_dropped"]
    first = lines[0]["fields"]
    assert first["adapter"] == "collections"
    assert first["records"] == 2_000
    assert first["state"] == "within"
