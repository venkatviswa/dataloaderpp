"""INT-007: one client cannot reach another client's workspaces or artifacts (ENV-09)."""

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.models import Artifact, Classification, new_id
from dataloaderpp.core.workspace import VolumeStatus, WorkspaceScopeError
from dataloaderpp.infrastructure.registry import SqliteRegistry
from dataloaderpp.infrastructure.workspace import FileWorkspaceStore


class _Volume:
    def check(self, folder: Path) -> VolumeStatus:
        return VolumeStatus.ENCRYPTED


@pytest.fixture
def services(tmp_path: Path) -> Iterator[tuple[RegistryService, WorkspaceService]]:
    store = SqliteRegistry.open(tmp_path / "registry.sqlite")
    try:
        registry = RegistryService(store)
        yield registry, WorkspaceService(store, registry, FileWorkspaceStore(tmp_path), _Volume())
    finally:
        store.close()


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


def test_one_client_cannot_list_open_or_read_another(
    services: tuple[RegistryService, WorkspaceService],
) -> None:
    registry, workspaces = services
    a = registry.create_client("Client A")
    b = registry.create_client("Client B")
    wa = workspaces.create(a.id, "A work").workspace
    artifact = _artifact(b"a only")
    workspaces.add_artifact(wa.id, artifact, b"a only", active_client=a.id)

    assert workspaces.list(b.id) == []
    assert workspaces.list(None) == []
    for active in (b.id, None):
        with pytest.raises(WorkspaceScopeError):
            workspaces.open(wa.id, active_client=active)
        with pytest.raises(WorkspaceScopeError):
            workspaces.list_artifacts(wa.id, active_client=active)
        with pytest.raises(WorkspaceScopeError):
            workspaces.read_artifact(wa.id, artifact.id, active_client=active)
        with pytest.raises(WorkspaceScopeError):
            workspaces.add_artifact(wa.id, _artifact(b"x"), b"x", active_client=active)
        with pytest.raises(WorkspaceScopeError):
            workspaces.close(wa.id, active_client=active)
        with pytest.raises(WorkspaceScopeError):
            workspaces.archive(wa.id, active_client=active)
    assert registry.list_recents(b.id) == []


def test_unassigned_work_is_not_reachable_from_a_client(
    services: tuple[RegistryService, WorkspaceService],
) -> None:
    registry, workspaces = services
    a = registry.create_client("Client A")
    offline = workspaces.create(None, "Offline").workspace
    assert workspaces.list(a.id) == []
    with pytest.raises(WorkspaceScopeError):
        workspaces.open(offline.id, active_client=a.id)


def test_folders_of_two_clients_do_not_nest(
    services: tuple[RegistryService, WorkspaceService],
) -> None:
    registry, workspaces = services
    a = registry.create_client("Client A")
    b = registry.create_client("Client B")
    fa = Path(workspaces.create(a.id, "W").workspace.folder)
    fb = Path(workspaces.create(b.id, "W").workspace.folder)
    assert fa.parent.parent != fb.parent.parent
    assert not fa.is_relative_to(fb.parent.parent)
    assert not fb.is_relative_to(fa.parent.parent)
