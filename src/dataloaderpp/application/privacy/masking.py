"""Run a masking policy over a table artifact (INT-140, SPEC §8.2, §8.3, AC-04).

A run needs a coverage report for the same table and the same policy (its fingerprint)
that passed: strict mode can't mask a table whose fields aren't all covered. The client's
masking key comes from the keyring; fixture sets are the client's approved test values,
read from TOML files the client provides.

The masked table is stored as a new derived artifact, still restricted: only the privacy
gate (INT-142) can mark it verified. Logs hold ids and counts only.
"""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import ClassVar, Final

from pydantic import ValidationError

from dataloaderpp.application.privacy.keys import MaskKeyService
from dataloaderpp.application.privacy.policies import COVERAGE_STEP
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.transforms.service import MASK_PREFIX
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import DataLoaderError, parse_contract
from dataloaderpp.core.masking import (
    STRATEGY_VERSION,
    AllocationFiles,
    AllocationStore,
    FixtureSet,
    MaskSummary,
    NamePools,
    mask_plan,
)
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.privacy_policy import CoverageReport, MaskingPolicy, PolicyMode
from dataloaderpp.core.profiling import ProfileNotATableError, ProfileStore
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import StagedArtifact
from dataloaderpp.engines.fake_rows import name_pools
from dataloaderpp.engines.masking import mask_table
from dataloaderpp.engines.transforms import schema_hash

MASK_STEP: Final = f"{MASK_PREFIX}1"
MAX_FIXTURE_BYTES: Final = 4 * 1024 * 1024
_LOGGER = logging.getLogger("dataloaderpp.privacy")


class FixtureFileInvalidError(DataLoaderError):
    code: ClassVar[str] = "privacy_fixture_file_invalid"


class MaskCoverageRequiredError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_coverage_required"

    def __init__(self, reason: str) -> None:
        super().__init__(
            f"Masking needs a passing coverage check of this policy on this table: {reason}."
        )


class MaskClientRequiredError(DataLoaderError):
    code: ClassVar[str] = "privacy_mask_client_required"

    def __init__(self) -> None:
        super().__init__(
            "Masking keys belong to a client; this workspace has none. Use a client's workspace."
        )


def parse_fixtures(text: str) -> FixtureSet:
    """A fixture set from TOML: ``set_id``, ``subtype``, ``approved = true`` and
    ``values``. Errors give the place, never a value."""
    if len(text.encode("utf-8")) > MAX_FIXTURE_BYTES:
        raise FixtureFileInvalidError("The fixture file is larger than 4 MB.")
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise FixtureFileInvalidError(
            f"The fixture file isn't valid TOML (line {error.lineno})."
        ) from None
    try:
        return FixtureSet.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "file"
        raise FixtureFileInvalidError(f"The fixture file has a problem at {where}.") from None


@dataclass(frozen=True, slots=True)
class MaskRun:
    table: Artifact
    summary: MaskSummary


def _utc_now() -> datetime:
    return datetime.now(UTC)


class MaskingService:
    """Mask a table artifact of the active client's workspace with a covered policy."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ProfileStore,
        keys: MaskKeyService,
        *,
        allocations: AllocationFiles | None = None,
        pools: Callable[[], NamePools] = name_pools,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._keys = keys
        self._allocations = allocations
        self._pools = pools
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _coverage(
        self, workspace_id: str, coverage: Artifact | None, table: Artifact, *, client: str | None
    ) -> CoverageReport:
        if coverage is None or coverage.step_version != COVERAGE_STEP:
            raise MaskCoverageRequiredError("the coverage report wasn't found")
        if coverage.parent_id != table.id:
            raise MaskCoverageRequiredError("the coverage report is for another table")
        body = self._workspaces.read_artifact(workspace_id, coverage.id, active_client=client)
        return CoverageReport.model_validate_json(body)

    @contextmanager
    def _open_allocations(
        self, client_id: str, policy: MaskingPolicy
    ) -> Iterator[AllocationStore | None]:
        if self._allocations is None:
            yield None
            return
        with self._allocations.open(client_id, policy.identity_namespace) as store:
            yield store

    def run(
        self,
        workspace_id: str,
        artifact_id: str,
        policy: MaskingPolicy,
        object_name: str,
        *,
        coverage_artifact_id: str,
        fixtures: Mapping[str, FixtureSet] | None = None,
        describe: ObjectDescribe | None = None,
        active_client: str | None,
    ) -> MaskRun:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        if workspace.client_id is None:
            raise MaskClientRequiredError
        artifacts = {
            a.id: a
            for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
        }
        table = artifacts.get(artifact_id)
        if table is None or not is_table(table.step_version):
            raise ProfileNotATableError
        report = self._coverage(
            workspace.id, artifacts.get(coverage_artifact_id), table, client=active_client
        )
        if report.policy_fingerprint != policy.fingerprint():
            raise MaskCoverageRequiredError("the policy changed since the coverage check")
        if report.object_name != object_name:
            raise MaskCoverageRequiredError("the coverage check was for another object")
        if not report.passed:
            raise MaskCoverageRequiredError("the coverage check has blocking findings")
        plan = mask_plan(policy, report)
        key = self._keys.key(workspace.client_id, policy)
        pools = self._pools()
        rules = policy.rules_for(object_name)
        lengths = (
            {f.name.lower(): f.length for f in describe.fields if f.length > 0}
            if describe is not None
            else {}
        )
        run_id = new_id("msk")
        with (
            self._store.database(workspace.folder),
            self._open_allocations(workspace.client_id, policy) as allocations,
        ):
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            target = self._store.scratch(workspace.folder) / f"{run_id}.parquet"
            try:
                rows, fields, dropped = mask_table(
                    source,
                    target,
                    plan,
                    key,
                    pools,
                    fixtures or {},
                    identity_column=rules.identity_key if rules is not None else None,
                    object_name=object_name,
                    strict=policy.mode is PolicyMode.STRICT_SANDBOX,
                    allocations=allocations,
                    lengths=lengths,
                )
                masked = parse_contract(
                    Artifact,
                    {
                        "id": new_id("art"),
                        "dataset_id": table.dataset_id,
                        "classification": Classification.DERIVED_RESTRICTED,
                        "sha256": sha256_file(target),
                        "schema_hash": schema_hash(target),
                        "row_count": rows,
                        "parent_id": table.id,
                        "step_version": MASK_STEP,
                        "created_at": self._now(),
                    },
                )
                self._workspaces.add_artifacts(
                    workspace.id, [StagedArtifact(masked, target)], active_client=active_client
                )
            finally:
                target.unlink(missing_ok=True)
        summary = MaskSummary(
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_fingerprint=report.policy_fingerprint,
            mode=policy.mode,
            object_name=object_name,
            strategy_version=STRATEGY_VERSION,
            pools_version=pools.version,
            rows=rows,
            fields=fields,
            dropped=dropped,
        )
        log_event(
            self._logger,
            logging.INFO,
            "privacy.mask.applied",
            workspace_id=workspace.id,
            table_artifact_id=table.id,
            masked_artifact_id=masked.id,
            rows=rows,
            fields=len(fields),
            dropped=len(dropped),
            unreadable=sum(f.unreadable for f in fields),
            allocated=sum(f.allocated or 0 for f in fields),
        )
        return MaskRun(table=masked, summary=summary)
