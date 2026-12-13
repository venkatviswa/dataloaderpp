"""INT-007: WorkspaceService rules (ENV-09, STO-06, STO-08, STO-09, ENC-01)."""

import hashlib
import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.bootstrap import workspace_services
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.registry import (
    RecentKind,
    RegistryArchivedError,
    RegistryConflictError,
    RegistryStatus,
)
from dataloaderpp.core.workspace import (
    Retention,
    VolumeStatus,
    WorkspaceLocation,
    WorkspaceMismatchError,
    WorkspaceNotFoundError,
    WorkspaceScopeError,
    WorkspaceState,
    WorkspaceWarning,
)
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import STATE_SCHEMA_VERSION, FileWorkspaceStore


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(seconds=1)
        return self.moment


class FakeVolume:
    def __init__(self, status: VolumeStatus = VolumeStatus.ENCRYPTED) -> None:
        self.status = status

    def check(self, folder: Path) -> VolumeStatus:
        return self.status


class Setup:
    def __init__(self, tmp_path: Path, logger: logging.Logger | None = None) -> None:
        self.data = tmp_path / "data"
        self.registry_store = SqliteRegistry.open(self.data / "registry.sqlite")
        clock = Clock()
        self.registry = RegistryService(self.registry_store, now=clock)
        self.store = FileWorkspaceStore(self.data)
        self.volume = FakeVolume()
        self.service = WorkspaceService(
            self.registry_store,
            self.registry,
            self.store,
            self.volume,
            now=clock,
            logger=logger,
        )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    s = Setup(tmp_path)
    try:
        yield s
    finally:
        s.registry_store.close()


def _artifact(content: bytes) -> Artifact:
    return Artifact(
        id=new_id("art"),
        dataset_id=new_id("ds"),
        classification=Classification.RAW_RESTRICTED,
        sha256=hashlib.sha256(content).hexdigest(),
        schema_hash="0" * 64,
        row_count=1,
        created_at=datetime(2026, 12, 13, tzinfo=UTC),
    )


def test_create_in_default_location(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    created = setup.service.create(client.id, "Q4 accounts")
    workspace = created.workspace
    assert created.warnings == ()
    assert workspace.location is WorkspaceLocation.DEFAULT
    assert workspace.retention is Retention.KEEP
    folder = Path(workspace.folder)
    assert folder.parent.parent.name == client.id.removeprefix("client_")
    assert folder.name == workspace.id.removeprefix("ws_")
    assert "Acme" not in workspace.folder
    assert "Q4" not in workspace.folder
    assert setup.store.read_state(workspace.folder) == WorkspaceState(
        workspace_id=workspace.id, client_id=client.id, schema_version=STATE_SCHEMA_VERSION
    )


def test_create_unassigned(setup: Setup) -> None:
    created = setup.service.create(None, "Offline prep")
    assert created.workspace.client_id is None
    assert "unassigned" in Path(created.workspace.folder).parts


def test_custom_location_warns(setup: Setup, tmp_path: Path) -> None:
    client = setup.registry.create_client("Acme")
    target = tmp_path / "elsewhere" / "acme-q4"
    created = setup.service.create(client.id, "Q4", folder=str(target))
    assert created.workspace.location is WorkspaceLocation.CUSTOM
    assert created.warnings == (WorkspaceWarning.CUSTOM_LOCATION_VISIBLE,)
    assert (target / "state.sqlite").exists()


def test_create_under_archived_client_is_refused(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    setup.registry.archive_client(client.id)
    with pytest.raises(RegistryArchivedError):
        setup.service.create(client.id, "Q4")


def test_list_is_client_scoped(setup: Setup) -> None:
    a = setup.registry.create_client("A")
    b = setup.registry.create_client("B")
    wa = setup.service.create(a.id, "One").workspace
    wb = setup.service.create(b.id, "Two").workspace
    wu = setup.service.create(None, "Three").workspace
    assert setup.service.list(a.id) == [wa]
    assert setup.service.list(b.id) == [wb]
    assert setup.service.list(None) == [wu]


def test_open_records_a_recent_and_recovers(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    workspace = setup.service.create(client.id, "Q4").workspace
    (Path(workspace.folder) / "tmp" / "orphan.tmp").write_bytes(b"x")
    opened = setup.service.open(workspace.id, active_client=client.id)
    assert opened.workspace == workspace
    assert opened.recovered == 1
    assert opened.warnings == ()
    recents = setup.registry.list_recents(client.id)
    assert [(r.kind, r.ref_id) for r in recents] == [(RecentKind.WORKSPACE, workspace.id)]


@pytest.mark.parametrize("status", [VolumeStatus.NOT_ENCRYPTED, VolumeStatus.UNKNOWN])
def test_open_warns_when_volume_not_confirmed(setup: Setup, status: VolumeStatus) -> None:
    setup.volume.status = status
    workspace = setup.service.create(None, "Offline").workspace
    opened = setup.service.open(workspace.id, active_client=None)
    assert opened.warnings == (WorkspaceWarning.VOLUME_NOT_CONFIRMED,)


def test_open_refuses_a_state_that_disagrees(setup: Setup) -> None:
    a = setup.registry.create_client("A")
    b = setup.registry.create_client("B")
    wa = setup.service.create(a.id, "One").workspace
    wb = setup.service.create(b.id, "Two").workspace
    state_a = Path(wa.folder) / "state.sqlite"
    state_b = Path(wb.folder) / "state.sqlite"
    state_b.chmod(0o600)
    state_b.write_bytes(state_a.read_bytes())
    with pytest.raises(WorkspaceMismatchError):
        setup.service.open(wb.id, active_client=b.id)


def test_open_unknown_workspace(setup: Setup) -> None:
    with pytest.raises(WorkspaceNotFoundError):
        setup.service.open(new_id("ws"), active_client=None)


def test_artifacts_through_an_open_workspace(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    workspace = setup.service.create(client.id, "Q4").workspace
    artifact = _artifact(b"data")
    setup.service.add_artifact(workspace.id, artifact, b"data", active_client=client.id)
    assert setup.service.list_artifacts(workspace.id, active_client=client.id) == [artifact]
    assert (
        setup.service.read_artifact(workspace.id, artifact.id, active_client=client.id) == b"data"
    )


def test_close_keeps_or_purges_by_retention(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    keep = setup.service.create(client.id, "Keep").workspace
    purge = setup.service.create(client.id, "Purge", retention=Retention.DELETE_ON_CLOSE).workspace
    for workspace in (keep, purge):
        setup.service.add_artifact(workspace.id, _artifact(b"x"), b"x", active_client=client.id)
    assert setup.service.close(keep.id, active_client=client.id) == 0
    assert setup.service.close(purge.id, active_client=client.id) == 1
    assert len(setup.service.list_artifacts(keep.id, active_client=client.id)) == 1
    assert setup.service.list_artifacts(purge.id, active_client=client.id) == []


def test_archive_keeps_the_folder(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    workspace = setup.service.create(client.id, "Q4").workspace
    archived = setup.service.archive(workspace.id, active_client=client.id)
    assert archived.status is RegistryStatus.ARCHIVED
    assert setup.service.list(client.id) == []
    assert setup.service.list(client.id, include_archived=True) == [archived]
    assert Path(workspace.folder).exists()
    with pytest.raises(RegistryArchivedError):
        setup.service.open(workspace.id, active_client=client.id)


def test_other_client_is_refused_like_not_found(setup: Setup) -> None:
    a = setup.registry.create_client("A")
    b = setup.registry.create_client("B")
    workspace = setup.service.create(a.id, "One").workspace
    with pytest.raises(WorkspaceScopeError) as caught:
        setup.service.open(workspace.id, active_client=b.id)
    assert str(caught.value) == str(WorkspaceNotFoundError())


def test_logs_hold_ids_not_names_or_paths(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.Logger("test.workspace")
    configure_logging(stream, Redactor(), logger=logger, level=logging.DEBUG)
    s = Setup(tmp_path, logger=logger)
    try:
        client = s.registry.create_client("Canary Client")
        workspace = s.service.create(client.id, "Canary Workspace").workspace
        s.service.open(workspace.id, active_client=client.id)
        s.service.close(workspace.id, active_client=client.id)
    finally:
        s.registry_store.close()
    text = stream.getvalue()
    events = {json.loads(line)["event"] for line in text.splitlines()}
    assert {"workspace.created", "workspace.opened", "workspace.closed"} <= events
    assert workspace.id in text
    assert "Canary" not in text
    assert str(tmp_path) not in text


def test_bootstrap_wires_the_data_folder(tmp_path: Path) -> None:
    environ = {"DLPP_DATA_DIR": str(tmp_path)}
    with workspace_services(environ) as (registry, workspaces):
        client = registry.create_client("Acme")
        workspace = workspaces.create(client.id, "Q4").workspace
    assert Path(workspace.folder).is_relative_to(tmp_path / "clients")
    with workspace_services(environ) as (_, workspaces):
        assert workspaces.list(client.id) == [workspace]


# INT-047: assign (ENV-09)


def test_assign_moves_a_default_workspace(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    created = setup.service.create(None, "Offline")
    content = b"x\n"
    artifact = _artifact(content)
    setup.service.add_artifact(created.workspace.id, artifact, content, active_client=None)
    moved = setup.service.assign(created.workspace.id, client.id)
    assert moved.client_id == client.id
    assert moved.folder == setup.store.default_folder(client.id, created.workspace.id)
    assert not Path(created.workspace.folder).exists()
    assert setup.service.list(None) == []
    assert setup.service.list(client.id) == [moved]
    opened = setup.service.open(moved.id, active_client=client.id)
    assert opened.workspace == moved
    assert setup.service.read_artifact(moved.id, artifact.id, active_client=client.id) == content


def test_assign_keeps_a_custom_folder(setup: Setup, tmp_path: Path) -> None:
    client = setup.registry.create_client("Acme")
    folder = str(tmp_path / "chosen")
    created = setup.service.create(None, "Offline", folder=folder)
    moved = setup.service.assign(created.workspace.id, client.id)
    assert moved.folder == created.workspace.folder
    assert setup.store.read_state(moved.folder).client_id == client.id


def test_assign_refuses_assigned_archived_and_bad_clients(setup: Setup) -> None:
    a = setup.registry.create_client("A")
    b = setup.registry.create_client("B")
    owned = setup.service.create(a.id, "Q4").workspace
    with pytest.raises(WorkspaceScopeError):
        setup.service.assign(owned.id, b.id)
    loose = setup.service.create(None, "Loose").workspace
    setup.registry.archive_client(b.id)
    with pytest.raises(RegistryArchivedError):
        setup.service.assign(loose.id, b.id)
    setup.service.archive(loose.id, active_client=None)
    with pytest.raises(RegistryArchivedError):
        setup.service.assign(loose.id, a.id)


def test_assign_rolls_back_on_a_name_clash(setup: Setup) -> None:
    client = setup.registry.create_client("Acme")
    setup.service.create(client.id, "Q4")
    loose = setup.service.create(None, "q4").workspace
    with pytest.raises(RegistryConflictError):
        setup.service.assign(loose.id, client.id)
    assert Path(loose.folder).is_dir()
    assert setup.store.read_state(loose.folder).client_id is None
    assert setup.service.list(None) == [loose]
    assert setup.service.open(loose.id, active_client=None).workspace == loose
