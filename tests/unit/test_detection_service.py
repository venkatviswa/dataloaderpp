"""INT-136: DetectionService keeps a scan as a derived artifact of the table (PRV-01, PRV-05)."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.privacy import STEP_VERSION, DetectionService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Classification
from dataloaderpp.core.privacy import CustomRule, CustomRuleInvalidError, SensitiveCategory
from dataloaderpp.core.profiling import ProfileNotATableError
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceNotFoundError, WorkspaceScopeError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = (
    b"Id,FirstName,Email,Legacy_Key__c\n"
    b"001,Ann,ann@example.invalid,LM-000001\n"
    b"002,Bob,bob@example.invalid,LM-000002\n"
)


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.registry_store = SqliteRegistry.open(tmp_path / "data" / "registry.sqlite")
        clock = Clock()
        registry = RegistryService(self.registry_store, now=clock)
        store = FileWorkspaceStore(tmp_path / "data")
        self.workspaces = WorkspaceService(
            self.registry_store, registry, store, Volume(), now=clock
        )
        self.detection = DetectionService(self.workspaces, store, now=clock, logger=logger)
        self.registry = registry
        self.client = registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "contacts.csv"
        source.write_bytes(CSV)
        self.imported = ImportService(self.workspaces, store, now=clock).import_csv(
            self.workspace.id, source, CsvOptions(), active_client=self.client.id
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def test_a_scan_is_kept_as_a_derived_artifact_of_the_table(setup: Setup) -> None:
    result = setup.detection.scan(
        setup.workspace.id, setup.imported.table.id, active_client=setup.client.id
    )

    flagged = {f.field_id: f.best.category for f in result.report.flagged() if f.best}
    assert flagged["FirstName"] is SensitiveCategory.NAME
    assert flagged["Email"] is SensitiveCategory.EMAIL
    artifact = result.artifact
    assert artifact.classification is Classification.DERIVED_RESTRICTED
    assert artifact.parent_id == setup.imported.table.id
    assert artifact.step_version == STEP_VERSION
    assert artifact.row_count == 2
    stored = setup.workspaces.read_artifact(
        setup.workspace.id, artifact.id, active_client=setup.client.id
    )
    assert json.loads(stored)["rows"] == 2
    assert b"example.invalid" not in stored


def test_custom_rules_are_used_and_named_in_the_report(setup: Setup) -> None:
    rule = CustomRule(id="legacy", category=SensitiveCategory.MEMBER_ID, aliases=("legacy key",))
    result = setup.detection.scan(
        setup.workspace.id,
        setup.imported.table.id,
        custom=(rule,),
        active_client=setup.client.id,
    )

    legacy = next(f for f in result.report.fields if f.field_id == "Legacy_Key__c")
    assert legacy.best is not None
    assert legacy.best.detector_id == "custom.legacy"
    assert result.report.custom_rules == ("legacy",)


def test_a_bad_pattern_is_refused_and_nothing_is_kept(setup: Setup) -> None:
    rule = CustomRule(id="bad", category=SensitiveCategory.MEMBER_ID, pattern="(")
    before = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)

    with pytest.raises(CustomRuleInvalidError):
        setup.detection.scan(
            setup.workspace.id,
            setup.imported.table.id,
            custom=(rule,),
            active_client=setup.client.id,
        )

    after = setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    assert after == before


def test_only_a_table_can_be_scanned(setup: Setup) -> None:
    with pytest.raises(ProfileNotATableError):
        setup.detection.scan(
            setup.workspace.id, setup.imported.source.id, active_client=setup.client.id
        )


def test_another_clients_workspace_is_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")

    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.detection.scan(setup.workspace.id, setup.imported.table.id, active_client=other.id)


def test_the_log_line_holds_counts_not_values(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.privacy.scan")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        s.detection.scan(s.workspace.id, s.imported.table.id, active_client=s.client.id)
    finally:
        s.registry_store.close()

    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    created = [e["fields"] for e in events if e.get("event") == "privacy.scan.created"]
    assert [(f["rows"], f["columns"], f["flagged"]) for f in created] == [(2, 4, 2)]
    for word in ("Ann", "FirstName", "contacts.csv", str(tmp_path)):
        assert word not in stream.getvalue()
    assert "example.invalid" not in stream.getvalue()
