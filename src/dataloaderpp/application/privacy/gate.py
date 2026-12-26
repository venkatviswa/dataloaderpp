"""The privacy gate service (INT-142, SPEC §8.6).

``verify`` checks a masked table against the policy and coverage report that made it and
the table it came from, runs the detectors over its kept fields, and keeps the redacted
report as a ``DERIVED_RESTRICTED`` artifact of the masked table: Verified or Blocked.

``approve`` freezes a verified table: the approval names the reviewer, the table's
checksum and the policy's fingerprint. ``status`` works out where a masked table stands
now; an approval whose table or policy changed since is voided (§8.6, back to
Classified). Strict release (INT-143) asks ``status`` before anything goes to a sandbox.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.application.privacy.masking import MASK_STEP
from dataloaderpp.application.privacy.policies import COVERAGE_STEP
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.masking import FixtureSet, NamePools, mask_plan
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.privacy import CustomRule, ObjectSensitivity, detectors
from dataloaderpp.core.privacy_gate import (
    GateApproval,
    GateBlockedError,
    GateCheck,
    GateDraftPolicyError,
    GateFinding,
    GateInputError,
    GateReport,
    GateReviewRequiredError,
    GateSeverity,
    GateStaleError,
    GateState,
    approval_state,
    gate_state,
    outcomes,
)
from dataloaderpp.core.privacy_policy import CoverageReport, MaskingPolicy, PolicyMode, Severity
from dataloaderpp.core.profiling import ProfileStore
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.workspace import ArtifactIntegrityError, Workspace
from dataloaderpp.engines.fake_rows import name_pools
from dataloaderpp.engines.privacy_gate import verify_masked
from dataloaderpp.engines.privacy_scan import scan_table

GATE_STEP: Final = "privacy-gate/1"
APPROVAL_STEP: Final = "privacy-approval/1"
_GATE_HASH: Final = hashlib.sha256(GATE_STEP.encode()).hexdigest()
_APPROVAL_HASH: Final = hashlib.sha256(APPROVAL_STEP.encode()).hexdigest()
_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class GateRun:
    report: GateReport
    artifact: Artifact


@dataclass(frozen=True, slots=True)
class GateStatus:
    state: GateState
    report: GateReport | None = None
    approval: GateApproval | None = None


def _block(check: GateCheck, message: str, *, count: int = 0) -> GateFinding:
    return GateFinding(check=check, severity=GateSeverity.BLOCK, count=count, message=message)


class PrivacyGateService:
    """Verify, approve and look up masked tables of the active client's workspaces."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ProfileStore,
        *,
        pools: Callable[[], NamePools] = name_pools,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._pools = pools
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _workspace(self, workspace_id: str, client: str | None) -> Workspace:
        workspace = self._workspaces.get(workspace_id, active_client=client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def _artifacts(self, workspace_id: str, client: str | None) -> dict[str, Artifact]:
        return {
            a.id: a for a in self._workspaces.list_artifacts(workspace_id, active_client=client)
        }

    def _masked(self, artifacts: Mapping[str, Artifact], masked_id: str) -> Artifact:
        masked = artifacts.get(masked_id)
        if masked is None or masked.step_version != MASK_STEP:
            raise GateInputError("that artifact isn't a masked table")
        return masked

    def _current_sha(
        self, workspace: Workspace, masked: Artifact, client: str | None
    ) -> str | None:
        """The masked file's checksum now; ``None`` when the workspace finds it changed."""
        try:
            path = self._workspaces.artifact_path(workspace.id, masked.id, active_client=client)
        except ArtifactIntegrityError:
            return None
        return sha256_file(path)

    def _store_json(
        self,
        workspace: Workspace,
        parent: Artifact,
        payload: bytes,
        *,
        step: str,
        schema: str,
        rows: int,
        client: str | None,
    ) -> Artifact:
        artifact = parse_contract(
            Artifact,
            {
                "id": new_id("art"),
                "dataset_id": parent.dataset_id,
                "classification": Classification.DERIVED_RESTRICTED,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "schema_hash": schema,
                "row_count": rows,
                "parent_id": parent.id,
                "step_version": step,
                "created_at": self._now(),
            },
        )
        self._workspaces.add_artifact(workspace.id, artifact, payload, active_client=client)
        return artifact

    def verify(
        self,
        workspace_id: str,
        masked_artifact_id: str,
        policy: MaskingPolicy,
        object_name: str,
        *,
        coverage_artifact_id: str,
        fixtures: Mapping[str, FixtureSet] | None = None,
        custom: tuple[CustomRule, ...] = (),
        sensitivity: ObjectSensitivity | None = None,
        active_client: str | None,
    ) -> GateRun:
        workspace = self._workspace(workspace_id, active_client)
        artifacts = self._artifacts(workspace.id, active_client)
        masked = self._masked(artifacts, masked_artifact_id)
        source = artifacts.get(masked.parent_id or "")
        if source is None or not is_table(source.step_version):
            raise GateInputError("the table it was masked from isn't in this workspace")
        coverage = artifacts.get(coverage_artifact_id)
        if coverage is None or coverage.step_version != COVERAGE_STEP:
            raise GateInputError("the coverage report wasn't found")
        if coverage.parent_id != source.id:
            raise GateInputError("the coverage report is for another table")
        report = CoverageReport.model_validate_json(
            self._workspaces.read_artifact(workspace.id, coverage.id, active_client=active_client)
        )
        if report.object_name != object_name:
            raise GateInputError("the coverage report is for another object")
        findings: list[GateFinding] = []
        current = self._current_sha(workspace, masked, active_client)
        sha256 = current or masked.sha256
        if current != masked.sha256:
            findings.append(_block(GateCheck.CHECKSUM, "the masked table changed after masking"))
        fingerprint = policy.fingerprint()
        if report.policy_fingerprint != fingerprint:
            findings.append(_block(GateCheck.POLICY, "the policy changed after the coverage check"))
        open_findings = sum(1 for f in report.findings if f.severity is Severity.BLOCKING)
        if not report.passed:
            findings.append(
                _block(
                    GateCheck.COVERAGE,
                    f"the coverage check has {open_findings} unresolved finding(s)",
                    count=open_findings,
                )
            )
        rows = masked.row_count
        plan = mask_plan(policy, report) if report.passed else ()
        if plan and not findings:
            source_path = self._workspaces.artifact_path(
                workspace.id, source.id, active_client=active_client
            )
            masked_path = self._workspaces.artifact_path(
                workspace.id, masked.id, active_client=active_client
            )
            rules = policy.rules_for(object_name)
            with self._store.database(workspace.folder) as con:
                scan = scan_table(
                    con,
                    masked_path,
                    detectors(custom),
                    custom_rules=tuple(r.id for r in custom),
                    sensitivity=sensitivity,
                )
            rows, checked = verify_masked(
                source_path,
                masked_path,
                plan,
                self._pools(),
                fixtures or {},
                identity_column=rules.identity_key if rules is not None else None,
                kept={f.field_id: f for f in scan.fields},
            )
            findings.extend(checked)
        categories: dict[str, int] = {}
        for _, rule in plan:
            categories[rule.classification.value] = categories.get(rule.classification.value, 0) + 1
        gate = GateReport(
            state=gate_state(tuple(findings)),
            masked_artifact_id=masked.id,
            masked_sha256=sha256,
            source_artifact_id=source.id,
            coverage_artifact_id=coverage.id,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_fingerprint=fingerprint,
            identity_namespace=policy.identity_namespace,
            key_ref=policy.key_ref,
            object_name=object_name,
            rows=rows,
            findings=tuple(findings),
            fields=outcomes(plan),
            categories=categories,
            created_at=self._now(),
        )
        artifact = self._store_json(
            workspace,
            masked,
            gate.model_dump_json().encode("utf-8"),
            step=GATE_STEP,
            schema=_GATE_HASH,
            rows=rows,
            client=active_client,
        )
        log_event(
            self._logger,
            logging.INFO,
            "privacy.gate.checked",
            workspace_id=workspace.id,
            masked_artifact_id=masked.id,
            gate_artifact_id=artifact.id,
            state=gate.state.value,
            blocking=len(gate.blocking()),
            review=len(gate.to_review()),
            findings=len(gate.findings),
        )
        return GateRun(report=gate, artifact=artifact)

    def approve(
        self,
        workspace_id: str,
        gate_artifact_id: str,
        policy: MaskingPolicy,
        *,
        reviewer: str,
        reviewed: bool = False,
        active_client: str | None,
    ) -> GateApproval:
        """Freeze a verified masked table. Review findings need ``reviewed``; a draft policy
        can't approve (§8.7)."""
        if policy.mode is PolicyMode.DRAFT:
            raise GateDraftPolicyError
        workspace = self._workspace(workspace_id, active_client)
        artifacts = self._artifacts(workspace.id, active_client)
        found = artifacts.get(gate_artifact_id)
        if found is None or found.step_version != GATE_STEP:
            raise GateInputError("that artifact isn't a gate report")
        gate = GateReport.model_validate_json(
            self._workspaces.read_artifact(workspace.id, found.id, active_client=active_client)
        )
        if gate.state is not GateState.VERIFIED:
            raise GateBlockedError(len(gate.blocking()))
        review = gate.to_review()
        if review and not reviewed:
            raise GateReviewRequiredError(len(review))
        masked = self._masked(artifacts, gate.masked_artifact_id)
        sha256 = self._current_sha(workspace, masked, active_client)
        if sha256 is None or sha256 != gate.masked_sha256:
            raise GateStaleError("masked table")
        if policy.fingerprint() != gate.policy_fingerprint:
            raise GateStaleError("policy")
        approval = parse_contract(
            GateApproval,
            {
                "gate_artifact_id": found.id,
                "masked_artifact_id": masked.id,
                "masked_sha256": sha256,
                "policy_fingerprint": gate.policy_fingerprint,
                "reviewer": reviewer,
                "reviewed": len(review),
                "approved_at": self._now(),
            },
        )
        stored = self._store_json(
            workspace,
            found,
            approval.model_dump_json().encode("utf-8"),
            step=APPROVAL_STEP,
            schema=_APPROVAL_HASH,
            rows=gate.rows,
            client=active_client,
        )
        log_event(
            self._logger,
            logging.INFO,
            "privacy.gate.approved",
            workspace_id=workspace.id,
            masked_artifact_id=masked.id,
            gate_artifact_id=found.id,
            approval_artifact_id=stored.id,
            reviewed=len(review),
        )
        return approval

    def released(
        self, workspace_id: str, masked_artifact_id: str, *, active_client: str | None
    ) -> GateReport | None:
        """The gate report that clears the masked table for a strict load (INT-143): its
        newest report is verified and approved, and the approval, the report, the record
        and the file on disk all still give the same checksum. None otherwise. Needs no
        policy: the approval holds the fingerprint of the policy it was given under."""
        workspace = self._workspace(workspace_id, active_client)
        artifacts = self._artifacts(workspace.id, active_client)
        masked = artifacts.get(masked_artifact_id)
        if masked is None or masked.step_version != MASK_STEP:
            return None
        reports = [
            a
            for a in artifacts.values()
            if a.step_version == GATE_STEP and a.parent_id == masked.id
        ]
        if not reports:
            return None
        newest = max(reports, key=lambda a: (a.created_at, a.id))
        gate = GateReport.model_validate_json(
            self._workspaces.read_artifact(workspace.id, newest.id, active_client=active_client)
        )
        approvals = [
            a
            for a in artifacts.values()
            if a.step_version == APPROVAL_STEP and a.parent_id == newest.id
        ]
        if gate.state is not GateState.VERIFIED or not approvals:
            return None
        latest = max(approvals, key=lambda a: (a.created_at, a.id))
        approval = GateApproval.model_validate_json(
            self._workspaces.read_artifact(workspace.id, latest.id, active_client=active_client)
        )
        sha256 = self._current_sha(workspace, masked, active_client)
        same = (
            approval.masked_artifact_id == masked.id
            and approval.gate_artifact_id == newest.id
            and approval.policy_fingerprint == gate.policy_fingerprint
            and approval.masked_sha256 == gate.masked_sha256 == masked.sha256 == sha256
        )
        return gate if same else None

    def status(
        self,
        workspace_id: str,
        masked_artifact_id: str,
        policy: MaskingPolicy,
        *,
        active_client: str | None,
    ) -> GateStatus:
        """Where the masked table stands now, from its newest gate report."""
        workspace = self._workspace(workspace_id, active_client)
        artifacts = self._artifacts(workspace.id, active_client)
        masked = self._masked(artifacts, masked_artifact_id)
        reports = [
            a
            for a in artifacts.values()
            if a.step_version == GATE_STEP and a.parent_id == masked.id
        ]
        if not reports:
            return GateStatus(state=GateState.MASKED_UNVERIFIED)
        newest = max(reports, key=lambda a: (a.created_at, a.id))
        gate = GateReport.model_validate_json(
            self._workspaces.read_artifact(workspace.id, newest.id, active_client=active_client)
        )
        approvals = [
            a
            for a in artifacts.values()
            if a.step_version == APPROVAL_STEP and a.parent_id == newest.id
        ]
        sha256 = self._current_sha(workspace, masked, active_client) or ""
        fingerprint = policy.fingerprint()
        if not approvals:
            stale = sha256 != gate.masked_sha256 or fingerprint != gate.policy_fingerprint
            return GateStatus(
                state=GateState.MASKED_UNVERIFIED if stale else gate.state, report=gate
            )
        latest = max(approvals, key=lambda a: (a.created_at, a.id))
        approval = GateApproval.model_validate_json(
            self._workspaces.read_artifact(workspace.id, latest.id, active_client=active_client)
        )
        return GateStatus(
            state=approval_state(approval, sha256=sha256, fingerprint=fingerprint),
            report=gate,
            approval=approval,
        )
