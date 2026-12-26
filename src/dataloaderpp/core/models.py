"""Core contracts: dataset, artifact, plan, job and approval (INT-005, SPEC §5, §11.2).

Every model is frozen, refuses unknown fields and keeps input values out of validation
errors. Times must carry a time zone. The job journal holds counts and references only,
never record values (§5.1).
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, cast

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, computed_field, field_validator

from dataloaderpp.core.errors import ApprovalMismatchError, InvalidTransitionError

_PREFIX = re.compile(r"^[a-z]{2,8}$")

#: An ID made by ``new_id``: a short lowercase prefix and 32 hex digits.
ID_PATTERN = r"^[a-z]{2,8}_[0-9a-f]{32}$"

EntityId = Annotated[str, Field(pattern=ID_PATTERN)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
OrgId = Annotated[str, Field(pattern=r"^00D[0-9A-Za-z]{12}(?:[0-9A-Za-z]{3})?$")]
ApiVersion = Annotated[str, Field(pattern=r"^[0-9]{2,3}\.0$")]
Count = Annotated[int, Field(ge=0)]
#: A translation table version (XREF-05), such as ``xref-3``.
TranslationVersion = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]


#: Bytes read per piece when a file is checksummed (INT-052).
HASH_CHUNK: Final = 1 << 20


def sha256_file(path: Path) -> str:
    """Return the SHA-256 of the file at ``path``, read in pieces of ``HASH_CHUNK`` bytes,
    so a large artifact is never held in memory to be checksummed (INT-052)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while piece := handle.read(HASH_CHUNK):
            digest.update(piece)
    return digest.hexdigest()


def new_id(prefix: str) -> str:
    """Return a new random ID such as ``art_<32 hex digits>``."""
    if not _PREFIX.fullmatch(prefix):
        msg = "An ID prefix is 2 to 8 lowercase letters."
        raise ValueError(msg)
    return f"{prefix}_{uuid.uuid4().hex}"


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Classification(StrEnum):
    """Artifact labels (§5.2). A label does not prove anonymization."""

    RAW_RESTRICTED = "RAW_RESTRICTED"
    DERIVED_RESTRICTED = "DERIVED_RESTRICTED"
    MASKED_UNVERIFIED = "MASKED_UNVERIFIED"
    MASKED_APPROVED = "MASKED_APPROVED"


class Dataset(_Contract):
    """A named dataset in a workspace; its versions are artifacts."""

    id: EntityId
    workspace_id: EntityId
    name: str = Field(min_length=1, max_length=200)
    created_at: AwareDatetime


class Artifact(_Contract):
    """An immutable version of a dataset, identified by its checksum."""

    id: EntityId
    dataset_id: EntityId
    classification: Classification
    sha256: Sha256
    schema_hash: Sha256
    row_count: Count
    parent_id: EntityId | None = None
    step_version: str | None = None
    created_at: AwareDatetime


class Operation(StrEnum):
    """Write operations a plan can carry."""

    INSERT = "insert"
    UPDATE = "update"
    UPSERT = "upsert"
    DELETE = "delete"


def sorted_settings(value: object) -> object:
    """Accept a mapping or pairs and return them sorted, so order never changes a hash.
    Anything else is returned as it is, for Pydantic to report."""
    pairs: list[object]
    if isinstance(value, Mapping):
        pairs = list(value.items())
    elif isinstance(value, list | tuple):
        pairs = list(value)
    else:
        return value
    try:
        return tuple(sorted(tuple(cast("Iterable[object]", pair)) for pair in pairs))
    except TypeError:
        return value  # Pydantic reports the bad shape.


class ExecutionPlan(_Contract):
    """A frozen plan. Everything but ``id`` and ``created_at`` is bound into ``plan_hash``."""

    id: EntityId
    artifact_id: EntityId
    artifact_sha256: Sha256
    mapping_sha256: Sha256
    target_org_id: OrgId
    target_environment_id: EntityId
    target_binding_id: EntityId
    target_profile_id: EntityId
    operation: Operation
    api_version: ApiVersion
    settings: tuple[tuple[str, str], ...] = ()
    translation_version: TranslationVersion | None = None
    policy_version: str | None = None
    created_at: AwareDatetime

    @field_validator("settings", mode="before")
    @classmethod
    def _sort_settings(cls, value: object) -> object:
        return sorted_settings(value)

    def setting(self, name: str) -> str | None:
        """Return one effective setting, or None when the plan does not set it."""
        return dict(self.settings).get(name)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def plan_hash(self) -> str:
        """SHA-256 of the plan's canonical JSON, without its ID and creation time."""
        bound = self.model_dump(mode="json", exclude={"id", "created_at", "plan_hash"})
        canonical = json.dumps(bound, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class JobState(StrEnum):
    """Durable job states (§11.2)."""

    DRAFT = "Draft"
    PREFLIGHTED = "Preflighted"
    APPROVED = "Approved"
    SUBMITTING = "Submitting"
    RUNNING = "Running"
    CANCEL_REQUESTED = "CancelRequested"
    UNKNOWN = "Unknown"
    COLLECTING = "Collecting"
    SUCCEEDED = "Succeeded"
    PARTIAL = "Partial"
    FAILED = "Failed"


_S = JobState

#: Every move the §11.2 state diagram allows. Anything else is refused.
ALLOWED_TRANSITIONS: dict[JobState, set[JobState]] = {
    _S.DRAFT: {_S.PREFLIGHTED},
    _S.PREFLIGHTED: {_S.APPROVED},
    _S.APPROVED: {_S.SUBMITTING},
    _S.SUBMITTING: {_S.RUNNING, _S.UNKNOWN},
    _S.RUNNING: {_S.COLLECTING, _S.CANCEL_REQUESTED},
    _S.CANCEL_REQUESTED: {_S.COLLECTING, _S.UNKNOWN},
    _S.UNKNOWN: {_S.COLLECTING},
    _S.COLLECTING: {_S.SUCCEEDED, _S.PARTIAL, _S.FAILED, _S.UNKNOWN},
    _S.PARTIAL: {_S.DRAFT},
    _S.FAILED: {_S.DRAFT},
    _S.SUCCEEDED: set(),
}

TERMINAL_STATES: set[JobState] = {state for state, ends in ALLOWED_TRANSITIONS.items() if not ends}


class Job(_Contract):
    """A job journal entry: state, remote handle and counts, never record values."""

    id: EntityId
    plan_id: EntityId
    state: JobState
    remote_job_id: str | None = None
    submitted: Count = 0
    succeeded: Count = 0
    failed: Count = 0
    unprocessed: Count = 0
    updated_at: AwareDatetime

    def transition(self, to: JobState, *, now: datetime) -> Job:
        """Return this job in state ``to``, or raise InvalidTransitionError."""
        if to not in ALLOWED_TRANSITIONS[self.state]:
            raise InvalidTransitionError(self.state.value, to.value)
        return self.model_copy(update={"state": to, "updated_at": now})


class ApprovalMethod(StrEnum):
    """How a human approved a plan (CLI-05): in the app, or by typing in a terminal."""

    UI = "ui"
    TERMINAL = "terminal"


class Approval(_Contract):
    """A human approval bound to one plan ID and its exact hash."""

    id: EntityId
    plan_id: EntityId
    plan_hash: Sha256
    approved_by: str = Field(min_length=1, max_length=200)
    method: ApprovalMethod
    approved_at: AwareDatetime
    #: INT-148: the approver ticked "I understand this is a production load". Needed on
    #: every approval of a plan whose target is production; False everywhere else.
    production_acknowledged: bool = False

    def covers(self, plan: ExecutionPlan) -> bool:
        """True only for the same plan with the same hash."""
        return self.plan_id == plan.id and self.plan_hash == plan.plan_hash


def require_approval(plan: ExecutionPlan, approval: Approval | None) -> None:
    """Raise ApprovalMismatchError unless ``approval`` covers ``plan`` exactly."""
    if approval is None:
        msg = "This plan has no approval."
        raise ApprovalMismatchError(msg)
    if not approval.covers(plan):
        msg = "The approval does not match this plan's hash; approve the plan again."
        raise ApprovalMismatchError(msg)
