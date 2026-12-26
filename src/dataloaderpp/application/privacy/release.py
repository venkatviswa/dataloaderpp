"""Strict privacy release at load time (INT-143, REL-03, CON-04, AC-06, AC-07).

``StrictReleaseService`` answers whether a workspace is strict (its own setting or its
client's), and refuses a strict load that isn't cleared: ``check`` takes the target org and
the table, and runs in ``PlanService.create`` and ``require_approved``, so every write path
(job start, each send, every adapter and a retry's new plan) passes it; ``check_mapping``
runs when a send builds its payload. A workspace that isn't strict passes untouched.

Logs carry IDs and codes only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Final

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.privacy.gate import PrivacyGateService
from dataloaderpp.application.privacy.masking import MASK_STEP
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bindings import EnvironmentBinding
from dataloaderpp.core.mapping import Mapping as FieldMapping
from dataloaderpp.core.masking import KEYED
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.privacy_gate import FieldOutcome, GateReport
from dataloaderpp.core.reconcile import RETRY_STEP
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.strict_release import (
    RELEASE_TYPES,
    StrictArtifactError,
    StrictExportError,
    StrictMappingError,
    StrictTargetError,
)
from dataloaderpp.core.validation_runs import CLEAN_STEP
from dataloaderpp.core.workspace import Workspace
from dataloaderpp.engines.privacy_gate import rows_outside

_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")
#: How many retry tables deep a chain may go before the check gives up and refuses.
_MAX_RETRY_DEPTH: Final = 64
#: Tables cut from a masked table by keeping some of its rows unchanged: a retry's rows
#: (INT-127) and Validate's clean rows, which Plan this load starts from (INT-088).
_ROW_SUBSETS: Final = frozenset({RETRY_STEP, CLEAN_STEP})

BindingOf = Callable[[str], EnvironmentBinding | None]


def _masking(outcome: FieldOutcome, report: GateReport) -> tuple[object, ...]:
    """What two fields must share for their made-up values to meet."""
    if outcome.strategy in KEYED:
        return (outcome.strategy, outcome.domain, report.identity_namespace, report.key_ref)
    return (outcome.strategy,)


class StrictReleaseService:
    """The strict privacy checks every write path runs before anything is sent."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        registry: RegistryService,
        gate: PrivacyGateService,
        *,
        binding_of: BindingOf,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._registry = registry
        self._gate = gate
        self._binding_of = binding_of
        self._logger = logger if logger is not None else _LOGGER

    def is_strict(self, workspace: Workspace) -> bool:
        """Strict when the workspace's own setting or its client's is on (STO-04)."""
        if workspace.strict_privacy:
            return True
        if workspace.client_id is None:
            return False
        return self._registry.get_client(workspace.client_id).strict_privacy

    def strict(self, client_id: str | None, workspace_id: str) -> bool:
        """Quick Load's question (QL-04): is this workspace strict?"""
        workspace = self._workspaces.get(workspace_id, active_client=client_id)
        return self.is_strict(workspace)

    def _refuse(self, workspace: Workspace, error: Exception, **fields: object) -> None:
        code = getattr(error, "code", "strict_release")
        log_event(
            self._logger,
            logging.WARNING,
            "privacy.release.refused",
            workspace_id=workspace.id,
            reason=Safe(str(code)),
            **fields,
        )

    def _artifacts(self, workspace: Workspace, client: str | None) -> dict[str, Artifact]:
        return {
            a.id: a for a in self._workspaces.list_artifacts(workspace.id, active_client=client)
        }

    def released_report(
        self, workspace: Workspace, artifact_id: str, *, active_client: str | None
    ) -> GateReport:
        """The approved gate report that clears the table: its own, or for a retry table or
        Validate's clean rows the report of the masked table they were cut from, once every
        row is checked to be an unchanged row of that masked table, on the same columns."""
        artifacts = self._artifacts(workspace, active_client)
        table = artifacts.get(artifact_id)
        if table is None:
            raise StrictArtifactError("the table isn't in this workspace.")
        root = table
        for _ in range(_MAX_RETRY_DEPTH):
            if root.step_version not in _ROW_SUBSETS or root.parent_id is None:
                break
            parent = artifacts.get(root.parent_id)
            if parent is None:
                break
            root = parent
        if root.step_version != MASK_STEP:
            raise StrictArtifactError("the table isn't a masked table.")
        report = self._gate.released(workspace.id, root.id, active_client=active_client)
        if report is None:
            raise StrictArtifactError(
                "the masked table has no privacy gate approval that still matches it."
            )
        if root.id != table.id:
            child = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            parent_path = self._workspaces.artifact_path(
                workspace.id, root.id, active_client=active_client
            )
            outside = rows_outside(child, parent_path)
            kind = "retry table" if table.step_version == RETRY_STEP else "table"
            if outside is None:
                raise StrictArtifactError(f"the {kind}'s columns differ from the masked table.")
            if outside:
                raise StrictArtifactError(
                    f"{outside} rows of the {kind} aren't unchanged rows of the masked table."
                )
        return report

    def check(
        self,
        workspace: Workspace,
        artifact_id: str,
        environment_id: str,
        *,
        active_client: str | None,
    ) -> None:
        """Refuse a strict load to anything but a verified sandbox or scratch org, or of
        anything but an approved masked table (or its clean or retry rows)."""
        if not self.is_strict(workspace):
            return
        binding = self._binding_of(environment_id)
        verified = None if binding is None else binding.verified_type
        if verified not in RELEASE_TYPES:
            error = StrictTargetError(verified)
            self._refuse(workspace, error, environment_id=environment_id)
            raise error
        try:
            report = self.released_report(workspace, artifact_id, active_client=active_client)
        except StrictArtifactError as error:
            self._refuse(workspace, error, artifact_id=artifact_id)
            raise
        log_event(
            self._logger,
            logging.INFO,
            "privacy.release.cleared",
            workspace_id=workspace.id,
            artifact_id=artifact_id,
            masked_artifact_id=report.masked_artifact_id,
            environment_id=environment_id,
        )

    def check_export(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> bool:
        """Refuse a file out of a strict workspace unless the table is an approved masked
        table, or Validate's clean rows or a retry table cut from one (INT-149, INT-151).
        True when the table passed as masked; False when the workspace isn't strict."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not self.is_strict(workspace):
            return False
        try:
            report = self.released_report(workspace, artifact_id, active_client=active_client)
        except StrictArtifactError as found:
            error = StrictExportError(found.reason)
            self._refuse(workspace, error, artifact_id=artifact_id)
            raise error from None
        log_event(
            self._logger,
            logging.INFO,
            "privacy.export.cleared",
            workspace_id=workspace.id,
            artifact_id=artifact_id,
            masked_artifact_id=report.masked_artifact_id,
        )
        return True

    def _parents(
        self, workspace: Workspace, object_name: str, active_client: str | None
    ) -> list[GateReport]:
        """Approved gate reports of other masked tables of ``object_name`` here."""
        found: list[GateReport] = []
        for artifact in self._artifacts(workspace, active_client).values():
            if artifact.step_version != MASK_STEP:
                continue
            report = self._gate.released(workspace.id, artifact.id, active_client=active_client)
            if report is not None and report.object_name.lower() == object_name.lower():
                found.append(report)
        return found

    def check_mapping(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping: FieldMapping,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
    ) -> None:
        """Refuse a strict load whose mapping sends a source record ID into a reference
        field, or whose lookup key can't meet its parent's masked key."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not self.is_strict(workspace):
            return
        report = self.released_report(workspace, artifact_id, active_client=active_client)
        outcomes: Mapping[str, FieldOutcome] = {o.field.lower(): o for o in report.fields}
        types = {f.name.lower(): f.type.lower() for f in describe.fields}
        for entry in mapping.fields:
            if entry.source is None:
                continue
            if entry.lookup is None:
                if entry.match_user_by is None and types.get(entry.target.lower()) == "reference":
                    error = StrictMappingError(
                        f"This workspace is in strict privacy mode, and {entry.target} would get "
                        "record IDs from the source. Link it to its parent by a key instead, or "
                        "give a constant ID from the target org."
                    )
                    self._refuse(workspace, error, artifact_id=artifact_id)
                    raise error
                continue
            mine = outcomes.get(entry.source.lower())
            if mine is None:
                continue
            parents = [
                (parent, outcome)
                for parent in self._parents(workspace, entry.lookup.object, active_client)
                for outcome in parent.fields
                if outcome.field.lower() == entry.lookup.field.lower()
            ]
            if parents and not any(
                _masking(outcome, parent) == _masking(mine, report) for parent, outcome in parents
            ):
                error = StrictMappingError(
                    f"This workspace is in strict privacy mode, and {entry.target} links by "
                    f"{entry.source}, which was masked differently from {entry.lookup.object}."
                    f"{entry.lookup.field}, so the keys won't meet. Mask both with the same "
                    "strategy, token domain and key."
                )
                self._refuse(workspace, error, artifact_id=artifact_id)
                raise error


class NotStrict:
    """For callers with no strict release service: nothing is strict and nothing refused."""

    def check_export(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> bool:
        return False

    def is_strict(self, workspace: Workspace) -> bool:
        return False

    def check(
        self,
        workspace: Workspace,
        artifact_id: str,
        environment_id: str,
        *,
        active_client: str | None,
    ) -> None:
        return None


__all__ = ["BindingOf", "NotStrict", "StrictReleaseService"]
