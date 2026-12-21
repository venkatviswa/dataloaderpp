"""Load Advisor service (INT-041, §11.8, ADV-06, ADV-08, ADV-09).

Offline, the advisor reads nothing and says what it could not check. Connected, it
describes each scenario object (and each declared parent) once and reads ``/limits``
once, through read-only sources (INT-043: or, as a schema snapshot, reads cached
describes and no ``/limits``): it holds no writer, builds no plan and approves
nothing. A describe or limits failure propagates, so a missing answer is never taken as
a pass. Log lines carry the mode and counts only; object and field names can name a
client.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from typing import Final, Protocol

from dataloaderpp.core.advisor import Advice, LineState, Mode, Scenario, advise
from dataloaderpp.core.failure_review import FailureSummary
from dataloaderpp.core.lookups import LookupReport
from dataloaderpp.core.preflight import PreflightReport
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.routing import BudgetPolicy, LimitsSource
from dataloaderpp.core.schema import ObjectDescribe, SchemaNotCachedError

_LOGGER: Final = logging.getLogger("dataloaderpp.advisor")


class DescribeReader(Protocol):
    """Anything that can describe one object: the schema service or a describe client."""

    def describe(self, object_name: str) -> ObjectDescribe: ...


class AdvisorService:
    def __init__(
        self,
        describes: DescribeReader | None = None,
        limits: LimitsSource | None = None,
        *,
        policy: BudgetPolicy | None = None,
        logger: logging.Logger | None = None,
        snapshot: bool = False,
    ) -> None:
        if snapshot and limits is not None:
            msg = "snapshot advice reads no /limits; pass one or the other"
            raise ValueError(msg)
        self._describes = describes
        self._limits = limits
        self._snapshot = snapshot
        self._policy = policy
        self._logger = logger if logger is not None else _LOGGER

    def _describe_all(self, scenario: Scenario) -> dict[str, ObjectDescribe] | None:
        if self._describes is None:
            return None
        wanted: dict[str, str] = {item.name.lower(): item.name for item in scenario.objects}
        for rel in scenario.relationships:
            wanted.setdefault(rel.parent.lower(), rel.parent)
        found: dict[str, ObjectDescribe] = {}
        for lower in sorted(wanted):
            try:
                found[lower] = self._describes.describe(wanted[lower])
            except SchemaNotCachedError:
                # A snapshot reads only what is cached; the advice names what was missing.
                # Connected, a missing describe still fails the advice (never a pass).
                if not self._snapshot:
                    raise
        return found

    def advise(
        self,
        scenario: Scenario,
        *,
        preflight: Mapping[str, PreflightReport] | None = None,
        lookups: Mapping[str, LookupReport] | None = None,
        loaded: Mapping[str, Collection[str]] | None = None,
        past: Sequence[FailureSummary] = (),
    ) -> Advice:
        """Advice for ``scenario``; ``loaded`` names the fields each object's load fills, so
        a lookup left out of the mapping needs no second pass (INT-111). ``past`` holds the
        kept failure summaries when past-failure warnings are on (INT-131)."""
        describes = self._describe_all(scenario)
        limits = self._limits.read_limits() if self._limits is not None else None
        advice = advise(
            scenario,
            describes=describes,
            limits=limits,
            preflight=preflight,
            lookups=lookups,
            policy=self._policy,
            snapshot=self._snapshot,
            loaded=loaded,
            past=past,
        )
        states = [line.state for line in advice.lines]
        log_event(
            self._logger,
            logging.INFO,
            "advisor.advised",
            mode=Safe(advice.mode.value),
            objects=len(scenario.objects),
            lines=len(advice.lines),
            blocked=states.count(LineState.BLOCKED),
            warnings=states.count(LineState.WARNING),
            connected=advice.mode is Mode.CONNECTED,
            snapshot=advice.mode is Mode.SNAPSHOT,
        )
        return advice
