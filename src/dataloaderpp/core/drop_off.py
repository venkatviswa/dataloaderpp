"""Drop-off trace: where every input row went, stage by stage (INT-133, §5, §11.3).

A trace follows one table, or the table a job loaded, back to its import. Each stage
(import, prepare, validate, load) has the rows that came in, the rows that went on and the
groups of rows that left, each with a fixed reason, the check or error code and field where
there is one, and the tables that hold those rows where one exists. Rows that the stored
records can't account for are counted as unexplained, never hidden, and so is any
difference between one stage's rows out and the next stage's rows in.

A trace holds counts, reason words, codes, API field names and artifact IDs only, never a
value or Salesforce's message text.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Final

from pydantic import Field, computed_field

from dataloaderpp.core.models import Count, EntityId, _Contract
from dataloaderpp.core.reconcile import Reconciliation, RowOutcome
from dataloaderpp.core.schema import ApiName

#: A check code (``bad_email``) or a Salesforce error code (``REQUIRED_FIELD_MISSING``).
CODE_PATTERN: Final = r"^[A-Za-z][A-Za-z0-9_]{0,79}$"
Code = Annotated[str, Field(pattern=CODE_PATTERN)]


class Stage(StrEnum):
    """The stages a row passes through, in order."""

    IMPORT = "import"
    PREPARE = "prepare"
    VALIDATE = "validate"
    LOAD = "load"


class DropReason(StrEnum):
    """Why a group of rows left a stage."""

    MALFORMED = "malformed"
    QUARANTINED = "quarantined"
    SKIPPED = "skipped"
    FILTERED = "filtered"
    DEDUPLICATED = "deduplicated"
    BLOCKED = "blocked"
    EXCLUDED = "excluded"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    UNPROCESSED = "unprocessed"
    UNKNOWN = "unknown"


class Drop(_Contract):
    """One group of rows that left a stage for one reason (and code and field)."""

    reason: DropReason
    rows: Annotated[int, Field(ge=1)]
    code: Code | None = None
    field: ApiName | None = None
    #: Tables that hold these rows, such as a quarantine table.
    artifact_ids: tuple[EntityId, ...] = ()

    @property
    def key(self) -> tuple[DropReason, str | None, str | None]:
        return (self.reason, self.code, self.field)


class StageStep(_Contract):
    """One stage, or one step of it: rows in, rows out and the groups that left."""

    stage: Stage
    rows_in: Count
    rows_out: Count
    drops: tuple[Drop, ...] = ()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def unexplained(self) -> int:
        """Rows that left without a recorded reason (negative if rows were added)."""
        return self.rows_in - self.rows_out - sum(drop.rows for drop in self.drops)


class DropOffTrace(_Contract):
    """Every stage of one table's way to Salesforce, in order."""

    table_artifact_id: EntityId
    job_id: EntityId | None = None
    stages: Annotated[tuple[StageStep, ...], Field(min_length=1)]
    #: Why the trace stops early, such as a retry table or a load that hasn't ended.
    notes: tuple[str, ...] = ()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def rows_start(self) -> int:
        return self.stages[0].rows_in

    @computed_field  # type: ignore[prop-decorator]
    @property
    def rows_end(self) -> int:
        return self.stages[-1].rows_out

    @computed_field  # type: ignore[prop-decorator]
    @property
    def gaps(self) -> int:
        """Rows lost (or added) between one stage's rows out and the next stage's rows in."""
        return sum(before.rows_out - after.rows_in for before, after in pairwise(self.stages))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def accounted(self) -> bool:
        """True when every row that left has a recorded reason."""
        return self.gaps == 0 and all(stage.unexplained == 0 for stage in self.stages)


def _merge(drops: Iterable[Drop]) -> tuple[Drop, ...]:
    rows: Counter[tuple[DropReason, str | None, str | None]] = Counter()
    tables: dict[tuple[DropReason, str | None, str | None], list[str]] = {}
    for drop in drops:
        rows[drop.key] += drop.rows
        held = tables.setdefault(drop.key, [])
        held.extend(found for found in drop.artifact_ids if found not in held)
    return tuple(
        Drop(reason=key[0], code=key[1], field=key[2], rows=count, artifact_ids=tuple(tables[key]))
        for key, count in rows.items()
    )


def build_trace(
    table_artifact_id: str,
    steps: Sequence[StageStep],
    *,
    job_id: str | None = None,
    notes: Sequence[str] = (),
) -> DropOffTrace:
    """Join steps, oldest first, into a trace: steps of one stage in a row become one. A
    stage can come back, such as a recipe run on a table kept from a validation run."""
    if not steps:
        msg = "A trace needs at least one step."
        raise ValueError(msg)
    joined: list[StageStep] = []
    for step in steps:
        if joined and joined[-1].stage is step.stage:
            last = joined[-1]
            joined[-1] = StageStep(
                stage=step.stage,
                rows_in=last.rows_in,
                rows_out=step.rows_out,
                drops=_merge((*last.drops, *step.drops)),
            )
        else:
            joined.append(step.model_copy(update={"drops": _merge(step.drops)}))
    return DropOffTrace(
        table_artifact_id=table_artifact_id,
        job_id=job_id,
        stages=tuple(joined),
        notes=tuple(notes),
    )


_LEFT: Final = {
    RowOutcome.FAILED: DropReason.FAILED,
    RowOutcome.ROLLED_BACK: DropReason.ROLLED_BACK,
    RowOutcome.UNPROCESSED: DropReason.UNPROCESSED,
    RowOutcome.UNKNOWN: DropReason.UNKNOWN,
}


def load_step(reconciliation: Reconciliation) -> StageStep:
    """The load stage of an ended job: committed rows go on; every other row is a drop,
    failed and rolled-back rows grouped by their first error's code and field."""
    groups: Counter[tuple[DropReason, str | None, str | None]] = Counter()
    committed = 0
    for result in reconciliation.rows:
        if result.outcome is RowOutcome.COMMITTED:
            committed += 1
            continue
        first = result.errors[0] if result.errors else None
        code = first.code if first is not None else None
        field = first.fields[0] if first is not None and first.fields else None
        groups[(_LEFT[result.outcome], code, field)] += 1
    drops = tuple(
        Drop(reason=reason, code=code, field=field, rows=count)
        for (reason, code, field), count in groups.items()
    )
    return StageStep(
        stage=Stage.LOAD, rows_in=len(reconciliation.rows), rows_out=committed, drops=drops
    )


__all__ = [
    "CODE_PATTERN",
    "Drop",
    "DropOffTrace",
    "DropReason",
    "Stage",
    "StageStep",
    "build_trace",
    "load_step",
]
