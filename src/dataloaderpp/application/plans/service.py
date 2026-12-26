"""The plan service (INT-033, CLI-05, CLI-06, XREF-05, CON-04, AC-11, AC-24).

``create`` freezes a request into a plan, reading the artifact's checksum from the
workspace. ``approve`` records an approval only when the user typed the plan's confirmation
phrase in the app or a terminal. ``require_approved`` is the gate every write path calls
before it submits: it rebuilds the hash from what is current now, so a change to the
artifact, mapping, settings, translation table version or binding stops the run, and it
checks again that the environment is still active and read-write.

Plans and approvals live in the workspace's ``state.sqlite`` and survive a restart. The log
gets IDs, the plan hash and counts; never a setting value or the approver's name.
"""

from __future__ import annotations

import builtins
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bindings import EnvironmentBinding
from dataloaderpp.core.errors import ApprovalMismatchError, DataLoaderError, parse_contract
from dataloaderpp.core.models import (
    Approval,
    ApprovalMethod,
    Artifact,
    ExecutionPlan,
    new_id,
)
from dataloaderpp.core.plans import (
    ConfirmationMismatchError,
    EnvironmentReadOnlyError,
    PlanChangedError,
    PlanNotATableError,
    PlanNotFoundError,
    PlanRequest,
    PlanStore,
    PlanTargetMismatchError,
    ProductionNotAcknowledgedError,
    confirmation_matches,
    confirmation_phrase,
    freeze,
    needs_production_acknowledgement,
)
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import AccessPolicy, Environment, RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactNotFoundError, Workspace

_LOGGER = logging.getLogger("dataloaderpp.plans")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class PlanView:
    """A plan, its target, its approvals and what the user types to approve it."""

    plan: ExecutionPlan
    environment: Environment
    approvals: tuple[Approval, ...]
    phrase: str

    @property
    def approved(self) -> bool:
        return any(approval.covers(self.plan) for approval in self.approvals)


@dataclass(frozen=True, slots=True)
class TargetPlan:
    """A saved plan that writes to one environment, and where it lives (ENV-12)."""

    plan: ExecutionPlan
    workspace_id: str
    workspace_name: str
    approved: bool


class ReleaseCheck(Protocol):
    """The strict privacy release check (INT-143): refuses a strict workspace's load to an
    org or of a table that strict mode doesn't allow."""

    def check(
        self,
        workspace: Workspace,
        artifact_id: str,
        environment_id: str,
        *,
        active_client: str | None,
    ) -> None: ...


class _NoRelease:
    def check(
        self,
        workspace: Workspace,
        artifact_id: str,
        environment_id: str,
        *,
        active_client: str | None,
    ) -> None:
        return None


class PlanService:
    """Create, show and approve plans in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        registry: RegistryService,
        store: PlanStore,
        *,
        release: ReleaseCheck | None = None,
        binding_of: Callable[[str], EnvironmentBinding | None] | None = None,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._registry = registry
        self._store = store
        self._binding_of = binding_of
        self._release: ReleaseCheck = release if release is not None else _NoRelease()
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    # Lookups

    def _active_workspace(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def needs_acknowledgement(self, environment_id: str) -> bool:
        """Whether a load to this environment needs the production acknowledgement
        (INT-148), by its declared type or the org its latest binding verified."""
        return self._production(self._registry.get_environment(environment_id))

    def _production(self, environment: Environment) -> bool:
        binding = None if self._binding_of is None else self._binding_of(environment.id)
        verified = None if binding is None else binding.verified_type
        return needs_production_acknowledgement(environment, verified)

    def _target(self, workspace: Workspace, environment_id: str) -> Environment:
        """The environment, if it is the workspace client's, active all the way up and
        read-write (CON-04, AC-24)."""
        environment = self._registry.get_environment(environment_id)
        family = self._registry.get_family(environment.org_family_id)
        if workspace.client_id is None or family.client_id != workspace.client_id:
            raise PlanTargetMismatchError
        if not self._registry.get_client(family.client_id).active:
            raise RegistryArchivedError("client")
        if not family.active:
            raise RegistryArchivedError("org family")
        if not environment.active:
            raise RegistryArchivedError("environment")
        if environment.access_policy is not AccessPolicy.READ_WRITE:
            raise EnvironmentReadOnlyError
        return environment

    def _artifact(
        self, workspace: Workspace, artifact_id: str, active_client: str | None
    ) -> Artifact:
        artifact = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if artifact is None:
            raise ArtifactNotFoundError
        if not is_table(artifact.step_version):
            raise PlanNotATableError
        return artifact

    def _plan(self, workspace: Workspace, plan_id: str) -> ExecutionPlan:
        plan = self._store.get_plan(workspace.folder, plan_id)
        if plan is None:
            raise PlanNotFoundError
        return plan

    def check_target(
        self, workspace_id: str, environment_id: str, *, active_client: str | None
    ) -> Environment:
        """The same target checks as ``create``, before there is a plan, so a guided path
        can refuse at its first step (Quick Load, INT-044)."""
        workspace = self._active_workspace(workspace_id, active_client)
        return self._target(workspace, environment_id)

    # Commands

    def create(
        self, workspace_id: str, request: PlanRequest, *, active_client: str | None
    ) -> ExecutionPlan:
        """Freeze ``request`` into a new plan (Draft in §11.2) and store it."""
        workspace = self._active_workspace(workspace_id, active_client)
        environment = self._target(workspace, request.target_environment_id)
        artifact = self._artifact(workspace, request.artifact_id, active_client)
        self._release.check(workspace, artifact.id, environment.id, active_client=active_client)
        plan = freeze(
            request,
            plan_id=new_id("plan"),
            artifact_sha256=artifact.sha256,
            created_at=self._now(),
        )
        self._store.record_plan(workspace.folder, plan)
        log_event(
            self._logger,
            logging.INFO,
            "plan.created",
            workspace_id=workspace.id,
            plan_id=plan.id,
            plan_hash=Safe(plan.plan_hash),
            environment_id=environment.id,
            operation=Safe(plan.operation.value),
            setting_count=len(plan.settings),
        )
        return plan

    def plans_for_target(self, client_id: str, environment_id: str) -> builtins.list[TargetPlan]:
        """Every saved plan in the client's active workspaces that targets the environment,
        oldest first, so a rebind can list the plans a changed org leaves blocked (ENV-12).
        A workspace whose state can't be read is skipped."""
        found: builtins.list[TargetPlan] = []
        for workspace in self._workspaces.list(client_id):
            try:
                plans = self._store.list_plans(workspace.folder)
            except DataLoaderError, OSError:
                continue
            for plan in plans:
                if plan.target_environment_id != environment_id:
                    continue
                try:
                    approvals = self._store.list_approvals(workspace.folder, plan.id)
                except DataLoaderError, OSError:
                    approvals = []
                found.append(
                    TargetPlan(
                        plan=plan,
                        workspace_id=workspace.id,
                        workspace_name=workspace.display_name,
                        approved=any(a.covers(plan) for a in approvals),
                    )
                )
        return found

    def list(self, workspace_id: str, *, active_client: str | None) -> builtins.list[ExecutionPlan]:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        return self._store.list_plans(workspace.folder)

    def show(self, workspace_id: str, plan_id: str, *, active_client: str | None) -> PlanView:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        plan = self._plan(workspace, plan_id)
        environment = self._registry.get_environment(plan.target_environment_id)
        return PlanView(
            plan=plan,
            environment=environment,
            approvals=tuple(self._store.list_approvals(workspace.folder, plan.id)),
            phrase=confirmation_phrase(plan, environment),
        )

    def approve(
        self,
        workspace_id: str,
        plan_id: str,
        *,
        typed: str,
        approved_by: str,
        method: ApprovalMethod,
        active_client: str | None,
        production_acknowledged: bool = False,
    ) -> Approval:
        """Record an approval when ``typed`` is the plan's confirmation phrase and, for a
        production target, the approver acknowledged a production load (INT-148). Only a
        person in the app or at a terminal can give one; there is no other method."""
        workspace = self._active_workspace(workspace_id, active_client)
        plan = self._plan(workspace, plan_id)
        environment = self._target(workspace, plan.target_environment_id)
        production = self._production(environment)
        if production and not production_acknowledged:
            raise ProductionNotAcknowledgedError
        approval = parse_contract(
            Approval,
            {
                "id": new_id("apr"),
                "plan_id": plan.id,
                "plan_hash": plan.plan_hash,
                "approved_by": approved_by,
                "method": method,
                "approved_at": self._now(),
                "production_acknowledged": production,
            },
        )
        if not confirmation_matches(typed, confirmation_phrase(plan, environment)):
            raise ConfirmationMismatchError
        self._store.record_approval(workspace.folder, approval)
        log_event(
            self._logger,
            logging.INFO,
            "plan.approved",
            workspace_id=workspace.id,
            plan_id=plan.id,
            approval_id=approval.id,
            method=Safe(approval.method.value),
            production_acknowledged=approval.production_acknowledged,
        )
        return approval

    def require_approved(
        self,
        workspace_id: str,
        plan_id: str,
        current: PlanRequest,
        *,
        active_client: str | None,
    ) -> tuple[ExecutionPlan, Approval]:
        """The plan and the approval that covers it, when nothing changed since it was
        made; otherwise ``plan_changed``, ``approval_mismatch``, ``environment_read_only``
        or ``registry_archived``. Every write path calls this just before it submits."""
        workspace = self._active_workspace(workspace_id, active_client)
        plan = self._plan(workspace, plan_id)
        artifact = self._artifact(workspace, current.artifact_id, active_client)
        rebuilt = freeze(
            current,
            plan_id=plan.id,
            artifact_sha256=artifact.sha256,
            created_at=plan.created_at,
        )
        if rebuilt.plan_hash != plan.plan_hash:
            raise PlanChangedError
        environment = self._target(workspace, plan.target_environment_id)
        self._release.check(
            workspace, artifact.id, plan.target_environment_id, active_client=active_client
        )
        approval = _covering(
            self._store.list_approvals(workspace.folder, plan.id),
            plan,
            production=self._production(environment),
        )
        log_event(
            self._logger,
            logging.INFO,
            "plan.cleared",
            workspace_id=workspace.id,
            plan_id=plan.id,
            approval_id=approval.id,
        )
        return plan, approval


def _covering(approvals: list[Approval], plan: ExecutionPlan, *, production: bool) -> Approval:
    """The newest approval that covers ``plan``; for a production target only one that
    acknowledged a production load counts (INT-148)."""
    covering = [a for a in reversed(approvals) if a.covers(plan)]
    if not covering:
        msg = "No approval matches this plan's hash; approve the plan first."
        raise ApprovalMismatchError(msg)
    found = next((a for a in covering if a.production_acknowledged or not production), None)
    if found is None:
        raise ProductionNotAcknowledgedError
    return found
