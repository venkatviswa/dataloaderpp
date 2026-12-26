"""The detection service (INT-136, PRV-01, PRV-05): scan a table for sensitive fields.

Only a table made by the import step or a transform can be scanned. It is read in the
workspace's locked DuckDB, every value of every column, and the report is kept as a
``DERIVED_RESTRICTED`` JSON artifact whose parent is the table. The report holds counts and
redacted shapes, never a record value; even so it stays inside the workspace and out of
``state.sqlite`` and the logs (ENC-06).
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.privacy import (
    DETECTORS_VERSION,
    CustomRule,
    DetectionReport,
    ObjectSensitivity,
    detectors,
)
from dataloaderpp.core.profiling import ProfileNotATableError, ProfileStore
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.engines.privacy_scan import scan_table

STEP_VERSION: Final = "privacy-scan/1"
_SCHEMA_HASH: Final = hashlib.sha256(f"{STEP_VERSION}|{DETECTORS_VERSION}".encode()).hexdigest()
_LOGGER = logging.getLogger("dataloaderpp.privacy")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class DetectionResult:
    report: DetectionReport
    artifact: Artifact


class DetectionService:
    """Scan table artifacts in a workspace of the active client for sensitive fields."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ProfileStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def scan(
        self,
        workspace_id: str,
        artifact_id: str,
        *,
        custom: tuple[CustomRule, ...] = (),
        sensitivity: ObjectSensitivity | None = None,
        active_client: str | None,
    ) -> DetectionResult:
        rules = detectors(custom)
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        table = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if table is None or not is_table(table.step_version):
            raise ProfileNotATableError
        with self._store.database(workspace.folder) as con:
            path = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            report = scan_table(
                con,
                path,
                rules,
                custom_rules=tuple(r.id for r in custom),
                sensitivity=sensitivity,
            )
            payload = report.model_dump_json().encode("utf-8")
            artifact = parse_contract(
                Artifact,
                {
                    "id": new_id("art"),
                    "dataset_id": table.dataset_id,
                    "classification": Classification.DERIVED_RESTRICTED,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "schema_hash": _SCHEMA_HASH,
                    "row_count": report.rows,
                    "parent_id": table.id,
                    "step_version": STEP_VERSION,
                    "created_at": self._now(),
                },
            )
            self._workspaces.add_artifact(
                workspace.id, artifact, payload, active_client=active_client
            )
        log_event(
            self._logger,
            logging.INFO,
            "privacy.scan.created",
            workspace_id=workspace.id,
            table_artifact_id=table.id,
            scan_artifact_id=artifact.id,
            rows=report.rows,
            columns=len(report.fields),
            flagged=len(report.flagged()),
            custom_rules=len(custom),
            org_labelled=sum(1 for f in report.fields if f.org is not None),
        )
        return DetectionResult(report=report, artifact=artifact)
