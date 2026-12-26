"""Frozen plans and approval records (INT-033, CLI-05, CLI-06, XREF-05, CON-04).

A ``PlanRequest`` says what the caller wants to load; the service freezes it, with the
artifact's checksum read from the workspace, into an ``ExecutionPlan`` whose hash binds the
artifact, mapping, settings, translation table version and target binding. An approval is
the user typing the plan's confirmation phrase; it covers that plan ID and hash only, so any
change needs a new plan and a new approval. Production confirmations start with the
environment's alias, so a production write is never approved by habit.
"""

from __future__ import annotations

import hmac
from datetime import datetime
from typing import Final, Protocol

from pydantic import AwareDatetime, field_validator

from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import (
    ApiVersion,
    Approval,
    EntityId,
    ExecutionPlan,
    Operation,
    OrgId,
    Sha256,
    TranslationVersion,
    _Contract,
    sorted_settings,
)
from dataloaderpp.core.registry import Environment, EnvironmentId, ExpectedType

#: How many characters of the plan hash the user types to approve.
CONFIRMATION_CHARS: Final = 8


class PlanRequest(_Contract):
    """What to plan. The artifact checksum is not here: the service reads it from the
    workspace, so a caller cannot approve one file and load another."""

    artifact_id: EntityId
    mapping_sha256: Sha256
    target_environment_id: EnvironmentId
    target_org_id: OrgId
    target_binding_id: EntityId
    target_profile_id: EntityId
    operation: Operation
    api_version: ApiVersion
    settings: tuple[tuple[str, str], ...] = ()
    translation_version: TranslationVersion | None = None
    policy_version: str | None = None

    @field_validator("settings", mode="before")
    @classmethod
    def _sort_settings(cls, value: object) -> object:
        return sorted_settings(value)


def freeze(
    request: PlanRequest,
    *,
    plan_id: str,
    artifact_sha256: str,
    created_at: AwareDatetime | datetime,
) -> ExecutionPlan:
    """The frozen plan for ``request`` over the artifact with ``artifact_sha256``."""
    return ExecutionPlan.model_validate(
        request.model_dump()
        | {"id": plan_id, "artifact_sha256": artifact_sha256, "created_at": created_at}
    )


def request_now(
    plan: ExecutionPlan, *, org_id: str, binding_id: str, profile_id: str, api_version: str
) -> PlanRequest:
    """The plan's request as it stands now: what the plan froze, with the org, binding,
    profile and API version of the session about to run it (INT-066). The job service
    compares it with the plan, so a changed binding needs a new plan."""
    fields = plan.model_dump(include=set(PlanRequest.model_fields))
    fields.update(
        target_org_id=org_id,
        target_binding_id=binding_id,
        target_profile_id=profile_id,
        api_version=api_version,
    )
    return PlanRequest.model_validate(fields)


def confirmation_phrase(plan: ExecutionPlan, environment: Environment) -> str:
    """What the user types to approve ``plan``: the start of its hash, for every target.
    Production asks for an acknowledgement as well (INT-148), not for its alias."""
    if environment.id != plan.target_environment_id:
        raise PlanTargetMismatchError
    return plan.plan_hash[:CONFIRMATION_CHARS]


def needs_production_acknowledgement(
    environment: Environment, verified: VerifiedType | None = None
) -> bool:
    """Whether approving a load to ``environment`` needs "I understand this is a production
    load" (INT-148): its declared type is production, or its latest binding verified a
    production org (CON-04), so relabelling a verified production never skips it."""
    return (
        environment.expected_type is ExpectedType.PRODUCTION or verified is VerifiedType.PRODUCTION
    )


def confirmation_matches(typed: str, phrase: str) -> bool:
    """Whether ``typed`` is ``phrase``: outer spaces trimmed, the hash part in any case.
    A phrase with words before the code needs them exactly as written."""
    text = typed.strip()
    prefix, _, short = phrase.rpartition(" ")
    typed_prefix, _, typed_short = text.rpartition(" ")
    if len(short) != CONFIRMATION_CHARS or len(typed_short) != CONFIRMATION_CHARS:
        return False
    same_prefix = hmac.compare_digest(typed_prefix.encode(), prefix.encode())
    same_short = hmac.compare_digest(typed_short.lower().encode(), short.lower().encode())
    return same_prefix and same_short


class PlanStore(Protocol):
    """Plans and approvals in a workspace's state. Rows are never deleted or updated."""

    def record_plan(self, folder: str, plan: ExecutionPlan) -> None: ...
    def get_plan(self, folder: str, plan_id: str) -> ExecutionPlan | None: ...
    def list_plans(self, folder: str) -> list[ExecutionPlan]: ...
    def record_approval(self, folder: str, approval: Approval) -> None: ...
    def list_approvals(self, folder: str, plan_id: str) -> list[Approval]: ...


# Errors. Messages hold no value, name or path.


class EnvironmentReadOnlyError(DataLoaderError):
    code = "environment_read_only"

    def __init__(self) -> None:
        super().__init__(
            "This environment is read-only, so nothing can be written to it. Change Writes "
            "to Allowed in Environments to load it."
        )


class ProductionNotAcknowledgedError(DataLoaderError):
    code = "production_not_acknowledged"

    def __init__(self) -> None:
        super().__init__(
            "This is a production load. Tick I understand this is a production load before "
            "you approve it."
        )


class PlanNotFoundError(DataLoaderError):
    code = "plan_not_found"

    def __init__(self) -> None:
        super().__init__("No plan with that ID in this workspace.")


class PlanTargetMismatchError(DataLoaderError):
    code = "plan_target_mismatch"

    def __init__(self) -> None:
        super().__init__(
            "The target environment does not belong to this workspace's client; a workspace "
            "with no client cannot plan a write."
        )


class ConfirmationMismatchError(DataLoaderError):
    code = "confirmation_mismatch"

    def __init__(self) -> None:
        super().__init__("The typed confirmation does not match this plan; nothing was approved.")


class PlanChangedError(DataLoaderError):
    code = "plan_changed"

    def __init__(self) -> None:
        super().__init__(
            "Something changed since this plan was made (artifact, mapping, settings, "
            "translation table, target or binding). Make a new plan and approve it."
        )


class PlanNotATableError(DataLoaderError):
    code = "plan_not_a_table"

    def __init__(self) -> None:
        super().__init__("Only a parsed or transformed table can be loaded.")


class PlanIntegrityError(DataLoaderError):
    code = "plan_integrity"

    def __init__(self) -> None:
        super().__init__("A stored plan no longer matches its hash; it cannot be used.")


__all__ = [
    "CONFIRMATION_CHARS",
    "ConfirmationMismatchError",
    "EnvironmentReadOnlyError",
    "PlanChangedError",
    "PlanIntegrityError",
    "PlanNotATableError",
    "PlanNotFoundError",
    "PlanRequest",
    "PlanStore",
    "PlanTargetMismatchError",
    "ProductionNotAcknowledgedError",
    "confirmation_matches",
    "confirmation_phrase",
    "freeze",
    "needs_production_acknowledgement",
    "request_now",
]
