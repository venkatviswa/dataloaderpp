"""One validation run: a table checked against a saved mapping version (INT-031, VAL-01-07).

A run merges three sets of findings: the value checks (INT-027), the lookup checks
(INT-028, against the target org when signed in, otherwise left unknown) and the
translation tables (INT-030). Every finding is a row's lineage number, a field and a check
code; no value is kept here, in the manifest or in the log. Rows the user excludes are
listed, with the reason, in the manifest of each table kept from the run.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Protocol

from pydantic import AwareDatetime, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.lookups import LOOKUP_CHECKS
from dataloaderpp.core.mapping import Operation, Readiness
from dataloaderpp.core.models import Count, EntityId, Sha256, _Contract
from dataloaderpp.core.preflight import ROW_CHECKS, CheckCount
from dataloaderpp.core.recipes import Slug
from dataloaderpp.core.schema import ApiName
from dataloaderpp.core.xref import XREF_CHECKS

#: Every check a validation run can report, with the readiness it sets on a row.
ALL_CHECKS: Final[dict[str, Readiness]] = {**ROW_CHECKS, **LOOKUP_CHECKS, **XREF_CHECKS}

#: The steps of the tables kept from a run; both are tables the export accepts.
CLEAN_STEP: Final = "validated/clean/1"
ISSUES_STEP: Final = "validated/issues/1"
VALIDATED_PREFIX: Final = "validated/"

#: The reason recorded for rows the user excluded by hand.
EXCLUDED_BY_USER: Final = "excluded_by_user"

ReasonCode = Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]
Lineage = Annotated[int, Field(ge=0)]


class LookupMode(StrEnum):
    """How lookups were checked: against the target org, or not at all (offline)."""

    CHECKED = "checked"
    OFFLINE = "offline"


class ValidationSummary(_Contract):
    """Rows by state and counts by check and field. ``rows_unknown`` are rows whose worst
    finding is unknown, such as a lookup not checked offline."""

    run_id: EntityId
    artifact_id: EntityId
    mapping_id: Slug
    mapping_version: Annotated[int, Field(ge=1, le=9999)]
    object_name: ApiName
    operation: Operation
    readiness: Readiness
    lookups: LookupMode
    rows: Count = 0
    rows_ready: Count = 0
    rows_warning: Count = 0
    rows_unknown: Count = 0
    rows_blocked: Count = 0
    rows_excluded: Count = 0
    counts: tuple[CheckCount, ...] = ()
    checked_at: AwareDatetime


class ExcludedRows(_Contract):
    """Rows left out of a kept table, by the reason they were left out."""

    reason: ReasonCode
    lineage: tuple[Lineage, ...]


class ValidationManifest(_Contract):
    """Written beside every table kept from a run (VAL-07): what it was checked against,
    how many rows it holds and which rows it left out."""

    artifact_id: EntityId
    source_artifact_id: EntityId
    source_sha256: Sha256
    step: str
    run_id: EntityId
    mapping_id: Slug
    mapping_version: int
    mapping_sha256: Sha256
    lookups: LookupMode
    rows: Count
    rows_left_out: Count
    left_out: tuple[ExcludedRows, ...] = ()
    created_at: AwareDatetime


class ValidationStore(Protocol):
    """What a validation run needs from the workspace's files."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...

    def scratch(self, folder: str) -> Path: ...

    def save_manifest(self, folder: str, artifact_id: str, text: str) -> None: ...

    def load_manifest(self, folder: str, artifact_id: str) -> str | None: ...


class ValidationNotATableError(DataLoaderError):
    code: ClassVar[str] = "validation_not_a_table"

    def __init__(self) -> None:
        super().__init__("Only a workspace table can be validated.")


class ValidationNothingToKeepError(DataLoaderError):
    code: ClassVar[str] = "validation_nothing_to_keep"

    def __init__(self) -> None:
        super().__init__("There are no rows to keep.")


class ValidationRunUnknownError(DataLoaderError):
    code: ClassVar[str] = "validation_run_unknown"

    def __init__(self) -> None:
        super().__init__("That validation run is not open any more. Run the checks again.")


def readiness_of(code: str) -> Readiness:
    """The readiness a check code sets; an unknown code counts as blocked."""
    return ALL_CHECKS.get(code, Readiness.BLOCKED)


__all__ = [
    "ALL_CHECKS",
    "CLEAN_STEP",
    "EXCLUDED_BY_USER",
    "ISSUES_STEP",
    "VALIDATED_PREFIX",
    "ExcludedRows",
    "LookupMode",
    "ValidationManifest",
    "ValidationNotATableError",
    "ValidationNothingToKeepError",
    "ValidationRunUnknownError",
    "ValidationStore",
    "ValidationSummary",
    "readiness_of",
]
