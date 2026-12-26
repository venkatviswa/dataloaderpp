"""Quick Load (INT-044, SPEC §3.4, QL-01 to QL-05, QL-08).

Quick Load is a five-step front door for one object: target, file, mapping, check, approve
and run. It is not a second engine: the application service calls the same import, mapping,
validation, routing, advisor, plan and job services as the workbench, so every gate applies
unchanged (QL-03). This module holds only what is Quick Load's own: which operations and
files it offers, the context every step shows, the check's blocking reasons and its errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import PurePath
from typing import ClassVar, Final

from dataloaderpp.core.advisor import Advice, LineState
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import MappingReport, Readiness
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.models import Operation
from dataloaderpp.core.registry import AccessPolicy, Environment, ExpectedType
from dataloaderpp.core.routing import BudgetReport, BudgetState, Route
from dataloaderpp.core.validation_runs import ValidationSummary

#: The operations Quick Load offers (QL-02). Delete goes to the workbench.
QUICK_OPERATIONS: Final = frozenset({Operation.INSERT, Operation.UPDATE, Operation.UPSERT})

#: The files Quick Load imports (QL-01, step 2). Anything else goes to the workbench.
QUICK_SUFFIXES: Final = frozenset({".csv", ".xlsx"})

_TYPE_WORDS: Final = {
    ExpectedType.PRODUCTION: "Production",
    ExpectedType.SANDBOX: "Sandbox",
    ExpectedType.DEVELOPER: "Developer Edition",
    ExpectedType.SCRATCH: "Scratch org",
}


class Step(StrEnum):
    """The five steps, in order (QL-01)."""

    TARGET = "target"
    FILE = "file"
    MAP = "map"
    CHECK = "check"
    RUN = "run"


class QuickLoadNeedsWorkbenchError(DataLoaderError):
    """Something Quick Load does not offer: the person is sent to the workbench (QL-02)."""

    code: ClassVar[str] = "quick_load_needs_workbench"

    def __init__(self, what: str) -> None:
        super().__init__(f"Quick Load doesn't offer {what}. Use the workbench for this load.")
        self.what = what


class QuickLoadStrictPrivacyError(DataLoaderError):
    """The workspace or client is in strict privacy mode: Quick Load refuses (QL-04)."""

    code: ClassVar[str] = "quick_load_strict_privacy"

    def __init__(self) -> None:
        super().__init__(
            "This workspace is in strict privacy mode, so Quick Load won't run: it never "
            "sends unmasked data. Mask the table and pass the privacy gate in the workbench instead."
        )


class QuickLoadNotReadyError(DataLoaderError):
    """The check found something that blocks the load; the person goes back to the mapping."""

    code: ClassVar[str] = "quick_load_not_ready"

    def __init__(self, reasons: tuple[str, ...]) -> None:
        super().__init__(
            f"The check found {len(reasons)} thing(s) that block this load. Fix the mapping "
            "or the file and check again."
        )
        self.reasons = reasons


class QuickLoadMappingChangedError(DataLoaderError):
    """The mapping is not the saved version the check used (INT-068): it changed after the
    check, or a plan names another version. The person checks again."""

    code: ClassVar[str] = "quick_load_mapping_changed"

    def __init__(self) -> None:
        super().__init__(
            "The mapping changed after the check, so no plan was made. Check again to load "
            "the mapping as it is now."
        )


class QuickLoadUnknownNotAcceptedError(DataLoaderError):
    """The check left results it could not settle, and the person has not accepted them
    (INT-069). Unknown results never block the load; they need an on-screen confirm (or the
    CLI's ``--accept-unknown``) before the plan is made."""

    code: ClassVar[str] = "quick_load_unknown_not_accepted"

    def __init__(self, unknowns: tuple[str, ...]) -> None:
        super().__init__(
            f"The check left {len(unknowns)} result(s) unknown. Read them and accept them "
            "before the plan is made, or fix the file and check again."
        )
        self.unknowns = unknowns


class UpsertKeyError(DataLoaderError):
    """An upsert needs an external ID field on the object, chosen at the target step."""

    code: ClassVar[str] = "quick_load_upsert_key"

    def __init__(self) -> None:
        super().__init__(
            "An upsert needs an external ID field on the object to match records by. Pick "
            "one, or choose insert or update."
        )


@dataclass(frozen=True, slots=True)
class QuickTarget:
    """Step 1: where the load goes and what it does. ``external_id_field`` is for upsert."""

    environment_id: str
    object_name: str
    operation: Operation
    external_id_field: str | None = None


@dataclass(frozen=True, slots=True)
class BoundOrg:
    """The verified binding a plan is frozen against, from a connected session."""

    org_id: str
    binding_id: str
    profile_id: str
    api_version: str
    verified_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class QuickContext:
    """What every step shows (QL-01): the path, the environment's type and whether it is
    read-only, and the org ID verified for this session if there is one."""

    client: str
    family: str
    environment: str
    expected_type: ExpectedType
    read_only: bool
    org_id: str | None = None
    verified: bool = False

    @property
    def breadcrumb(self) -> str:
        return f"{self.client} / {self.family} / {self.environment}"

    @property
    def type_text(self) -> str:
        words = _TYPE_WORDS[self.expected_type]
        return f"{words} · read-only" if self.read_only else words

    @property
    def org_text(self) -> str:
        if self.org_id is None:
            return "Org ID not verified yet: sign in to check it"
        return f"Org {self.org_id} ✓ Verified" if self.verified else f"Org {self.org_id}"

    @property
    def text(self) -> str:
        return f"{self.breadcrumb} · {self.type_text} · {self.org_text}"


def context_for(
    client: str, family: str, environment: Environment, bound: BoundOrg | None
) -> QuickContext:
    return QuickContext(
        client=client,
        family=family,
        environment=environment.alias,
        expected_type=environment.expected_type,
        read_only=environment.access_policy is not AccessPolicy.READ_WRITE,
        org_id=None if bound is None else bound.org_id,
        verified=bound is not None and bound.verified_at is not None,
    )


def require_operation(operation: Operation) -> None:
    if operation not in QUICK_OPERATIONS:
        raise QuickLoadNeedsWorkbenchError(f"the {operation.value} operation")


def require_file(path: PurePath) -> str:
    """The file's suffix in lower case, when Quick Load imports it."""
    suffix = path.suffix.lower()
    if suffix not in QUICK_SUFFIXES:
        raise QuickLoadNeedsWorkbenchError("this kind of file (only CSV and XLSX)")
    return suffix


@dataclass(frozen=True, slots=True)
class QuickCheck:
    """Step 4: everything the check found, read-only (QL-05, QL-08)."""

    mapping: MappingReport
    validation: ValidationSummary
    route: Route
    budget: BudgetReport
    advice: Advice
    settings_lines: tuple[str, ...]
    #: The saved mapping version the check used; the plan freezes its hash (INT-068).
    mapping_version: MappingVersion
    #: The version of the owner match tables the check used (INT-118); the plan freezes it,
    #: and the send uses only tables that give it.
    owner_version: str | None = None

    @property
    def blocking_reasons(self) -> tuple[str, ...]:
        reasons: list[str] = []
        if self.mapping.readiness is Readiness.BLOCKED:
            reasons.append("The mapping is not ready for the object.")
        if self.validation.rows_blocked:
            rows = self.validation.rows_blocked
            reasons.append(f"{rows:,} row(s) would fail in Salesforce.")
        if self.budget.state is BudgetState.BLOCKED:
            reasons.append("The load would use too much of the org's daily allocation.")
        if self.advice.blocked:
            reasons.append("The Load Advisor found a block.")
        return tuple(reasons)

    @property
    def ready(self) -> bool:
        return not self.blocking_reasons

    @property
    def unknowns(self) -> tuple[str, ...]:
        """What the check could not settle (INT-069). It never blocks the load; the person
        accepts it on screen before the plan is made."""
        found: list[str] = []
        if self.mapping.readiness is Readiness.UNKNOWN:
            found.append("The mapping's fit for the object could not be fully checked.")
        if self.validation.rows_unknown:
            rows = self.validation.rows_unknown
            found.append(f"{rows:,} row(s) could not be fully checked, so their result is unknown.")
        return tuple(found)

    @property
    def warnings(self) -> tuple[str, ...]:
        """Every warning the approval shows (INT-069): the mapping's, the rows' and the Load
        Advisor's, so the count is not the Advisor's alone."""
        found: list[str] = []
        if self.mapping.readiness is Readiness.WARNING:
            found.append("The mapping has warnings for the object.")
        if self.validation.rows_warning:
            found.append(f"{self.validation.rows_warning:,} row(s) have validation warnings.")
        found.extend(line.text for line in self.advice.lines if line.state is LineState.WARNING)
        return tuple(found)
