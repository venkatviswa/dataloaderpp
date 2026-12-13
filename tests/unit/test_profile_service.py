"""INT-011: ProfileService stores a profile as a derived artifact of the table (EXP-03 to 06)."""

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.profiling import ProfileService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import profile_service
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Classification
from dataloaderpp.core.profiling import DatasetProfile, ProfileNotATableError, ProfileOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceNotFoundError, WorkspaceScopeError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore

CSV = b"Id,Amount,Name\n001,10,Ann\n002,20,Bob\n003,,Ann\n"


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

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
        self.profiles = ProfileService(self.workspaces, store, now=clock, logger=logger)
        self.registry = registry
        self.client = registry.create_client("Acme")
        self.workspace = self.workspaces.create(self.client.id, "Q4").workspace
        source = tmp_path / "accounts.csv"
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


def test_profile_stored_as_derived_artifact(setup: Setup) -> None:
    result = setup.profiles.profile(
        setup.workspace.id, setup.imported.table.id, ProfileOptions(), active_client=setup.client.id
    )
    assert result.profile.rows == 3
    assert [c.name for c in result.profile.columns] == ["Id", "Amount", "Name"]
    artifact = result.artifact
    assert artifact.classification is Classification.DERIVED_RESTRICTED
    assert artifact.parent_id == setup.imported.table.id
    assert artifact.dataset_id == setup.imported.dataset_id
    assert artifact.step_version == "profile/1"
    stored = setup.workspaces.read_artifact(
        setup.workspace.id, artifact.id, active_client=setup.client.id
    )
    assert DatasetProfile.model_validate_json(stored) == result.profile
    ids = {
        a.id
        for a in setup.workspaces.list_artifacts(setup.workspace.id, active_client=setup.client.id)
    }
    assert artifact.id in ids


def test_source_artifact_refused(setup: Setup) -> None:
    with pytest.raises(ProfileNotATableError):
        setup.profiles.profile(
            setup.workspace.id,
            setup.imported.source.id,
            ProfileOptions(),
            active_client=setup.client.id,
        )


def test_another_clients_workspace_refused(setup: Setup) -> None:
    other = setup.registry.create_client("Globex")
    with pytest.raises((WorkspaceNotFoundError, WorkspaceScopeError)):
        setup.profiles.profile(
            setup.workspace.id, setup.imported.table.id, ProfileOptions(), active_client=other.id
        )


def test_logs_carry_ids_and_counts_only(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.profiles")
    configure_logging(stream, Redactor(), logger=logger)
    s = Setup(tmp_path, logger=logger)
    try:
        result = s.profiles.profile(
            s.workspace.id,
            s.imported.table.id,
            ProfileOptions(include_values=True),
            active_client=s.client.id,
        )
    finally:
        s.registry_store.close()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    created = [e for e in events if e.get("event") == "profile.created"]
    assert created
    assert created[0]["fields"]["profile_artifact_id"] == result.artifact.id
    assert created[0]["fields"]["rows"] == 3
    for word in ("Ann", "Amount", "accounts.csv", str(tmp_path)):
        assert word not in stream.getvalue()


def test_bootstrap_builds_the_service(tmp_path: Path) -> None:
    with profile_service({"DLPP_DATA_DIR": str(tmp_path)}) as service:
        assert isinstance(service, ProfileService)
