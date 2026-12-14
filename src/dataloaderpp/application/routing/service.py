"""Routing service (INT-035, §9.3, BUD-01-05): pick the API, estimate, check the budget.

``assess`` reads ``/limits`` when a source is connected and leaves the budget "not checked"
offline. ``require_within_budget`` refuses a blocked plan before approval, and ``recheck``
reads the limits afresh at submit and stops the run when the allocation has dropped below
the block line. Log lines carry the adapter, counts and states only: an object name can
name a client.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.core.load_settings import Adapter, LoadSettings
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.routing import (
    DEFAULT_THRESHOLD,
    BudgetBlockedError,
    BudgetDroppedError,
    BudgetPolicy,
    BudgetReport,
    BudgetState,
    CostEstimate,
    LimitsSource,
    LimitsUnavailableError,
    Route,
    check_budget,
    estimate_cost,
    recheck_budget,
    recommend,
)

_LOGGER: Final = logging.getLogger("dataloaderpp.routing")


@dataclass(frozen=True, slots=True)
class Assessment:
    """A load's route, its estimate and the budget report at planning time."""

    route: Route
    estimate: CostEstimate
    budget: BudgetReport


def _now() -> datetime:
    return datetime.now(UTC)


class RoutingService:
    def __init__(
        self,
        limits: LimitsSource | None,
        *,
        policy: BudgetPolicy | None = None,
        threshold: int = DEFAULT_THRESHOLD,
        clock: Callable[[], datetime] = _now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._limits = limits
        self._policy = policy if policy is not None else BudgetPolicy()
        self._threshold = threshold
        self._clock = clock
        self._logger = logger if logger is not None else _LOGGER

    def _log(self, event: str, estimate: CostEstimate, report: BudgetReport) -> None:
        log_event(
            self._logger,
            logging.INFO,
            f"routing.{event}",
            adapter=Safe(estimate.adapter.value),
            records=estimate.records,
            api_requests=estimate.api_requests,
            bulk_batches=estimate.bulk_batches,
            state=Safe(report.state.value),
        )

    def assess(
        self,
        records: int,
        object_name: str,
        settings: LoadSettings,
        *,
        preferred: Adapter | None = None,
        extra_requests: int = 0,
        bulk_jobs: Sequence[int] | None = None,
    ) -> Assessment:
        route = recommend(
            records, object_name, settings, threshold=self._threshold, preferred=preferred
        )
        estimate = estimate_cost(
            route, settings, extra_requests=extra_requests, bulk_jobs=bulk_jobs
        )
        limits = self._limits.read_limits() if self._limits is not None else None
        report = check_budget(estimate, limits, self._policy)
        self._log("assessed", estimate, report)
        return Assessment(route=route, estimate=estimate, budget=report)

    def require_within_budget(self, assessment: Assessment) -> None:
        """Refuse a plan whose budget is blocked; warnings and offline plans pass."""
        if assessment.budget.state is BudgetState.BLOCKED:
            raise BudgetBlockedError(assessment.budget)

    def recheck(self, assessment: Assessment) -> BudgetReport:
        """Read the limits afresh at submit; raise ``BudgetDroppedError`` when they block."""
        if self._limits is None:
            raise LimitsUnavailableError(
                "The org's limits cannot be read offline; connect before submitting a load."
            )
        fresh = self._limits.read_limits()
        try:
            report = recheck_budget(assessment.estimate, fresh, self._policy, now=self._clock())
        except BudgetDroppedError as error:
            self._log("budget_dropped", assessment.estimate, error.report)
            raise
        self._log("rechecked", assessment.estimate, report)
        return report
