"""Masking policy files and the coverage check (INT-138, PRV-04, PRV-06, SPEC §8.5).

A policy file is TOML (read with ``tomllib``, written with ``tomli-w``), at most 1 MB.
An error names where in the file the problem is and what is wrong, never a value from it.

``CoverageService.check`` reads the outgoing columns of a table artifact, takes the scan of
that same table when one is given, checks the policy against them and keeps the coverage
report as a ``DERIVED_RESTRICTED`` artifact of the table. The report holds field names,
classifications and strategies, never a record value.
"""

from __future__ import annotations

import hashlib
import logging
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, ClassVar, Final

import tomli_w
from pydantic import ValidationError

from dataloaderpp.application.privacy.detection import STEP_VERSION as SCAN_STEP
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import DataLoaderError, parse_contract
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.privacy import DetectionReport
from dataloaderpp.core.privacy_policy import (
    CoverageReport,
    MaskingPolicy,
    PolicyInvalidError,
    check_coverage,
)
from dataloaderpp.core.profiling import ProfileNotATableError, ProfileStore
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.privacy_scan import table_columns

MAX_POLICY_BYTES: Final = 1024 * 1024
COVERAGE_STEP: Final = "privacy-coverage/1"
_SCHEMA_HASH: Final = hashlib.sha256(COVERAGE_STEP.encode()).hexdigest()
_LOGGER: Final = logging.getLogger("dataloaderpp.privacy")


class ScanNotForTableError(DataLoaderError):
    code: ClassVar[str] = "privacy_scan_not_for_table"

    def __init__(self) -> None:
        super().__init__(
            "That scan was made from another table. Scan this table, then check coverage."
        )


def _where(loc: tuple[int | str, ...]) -> str:
    return ".".join(str(part) for part in loc) or "the file"


def parse_policy(text: str) -> MaskingPolicy:
    """Read a policy from TOML text."""
    if len(text.encode("utf-8")) > MAX_POLICY_BYTES:
        raise PolicyInvalidError("The policy file is larger than 1 MB.")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        line = getattr(error, "lineno", None)
        where = f" (line {line})" if line else ""
        raise PolicyInvalidError(f"The policy file isn't valid TOML{where}.") from None
    try:
        return MaskingPolicy.model_validate(data)
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        message = str(first.get("msg", "invalid")).removeprefix("Value error, ")
        raise PolicyInvalidError(
            f"The policy file has a problem at {_where(tuple(first.get('loc', ())))}: {message}"
        ) from None


def policy_text(policy: MaskingPolicy) -> str:
    """The policy as TOML. Field rules leave out settings that keep their default."""
    data: dict[str, Any] = policy.model_dump(mode="json", exclude={"objects"})
    objects: dict[str, Any] = {}
    for object_name, rules in policy.objects.items():
        entry: dict[str, Any] = {}
        if rules.identity_key is not None:
            entry["identity_key"] = rules.identity_key
        entry["fields"] = {
            name: rule.model_dump(mode="json", exclude_defaults=True)
            | {"classification": rule.classification.value, "strategy": rule.strategy.value}
            for name, rule in rules.fields.items()
        }
        objects[object_name] = entry
    data["objects"] = objects
    return tomli_w.dumps(data)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class CoverageService:
    """Check a masking policy against a table artifact of the active client's workspace."""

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

    def check(
        self,
        workspace_id: str,
        artifact_id: str,
        policy: MaskingPolicy,
        object_name: str,
        *,
        scan_artifact_id: str | None = None,
        describe: ObjectDescribe | None = None,
        active_client: str | None,
    ) -> CoverageReport:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        artifacts = {
            a.id: a
            for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
        }
        table = artifacts.get(artifact_id)
        if table is None or not is_table(table.step_version):
            raise ProfileNotATableError
        detection = None
        if scan_artifact_id is not None:
            scan = artifacts.get(scan_artifact_id)
            if scan is None or scan.step_version != SCAN_STEP or scan.parent_id != table.id:
                raise ScanNotForTableError
            body = self._workspaces.read_artifact(
                workspace.id, scan.id, active_client=active_client
            )
            detection = DetectionReport.model_validate_json(body)
        with self._store.database(workspace.folder) as con:
            path = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            outgoing = table_columns(con, path)
        report = check_coverage(
            policy,
            object_name,
            outgoing,
            detection=detection,
            describe=describe,
            artifact_id=table.id,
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
                "row_count": len(report.fields),
                "parent_id": table.id,
                "step_version": COVERAGE_STEP,
                "created_at": self._now(),
            },
        )
        self._workspaces.add_artifact(
            workspace.id,
            artifact,
            payload,
            active_client=active_client,
        )
        log_event(
            self._logger,
            logging.INFO,
            "privacy.coverage.checked",
            workspace_id=workspace.id,
            table_artifact_id=table.id,
            coverage_artifact_id=artifact.id,
            fields=len(report.fields),
            blocking=sum(1 for f in report.findings if f.severity == "blocking"),
            passed=report.passed,
        )
        return report
