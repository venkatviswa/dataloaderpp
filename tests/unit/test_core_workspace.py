"""INT-007: workspace contracts (ENV-09, STO-06, STO-09)."""

from datetime import UTC, datetime

import pytest

from dataloaderpp.core.errors import ContractError, DataLoaderError, parse_contract
from dataloaderpp.core.registry import RegistryStatus, new_client_id
from dataloaderpp.core.workspace import (
    ArtifactExistsError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    Retention,
    VolumeStatus,
    Workspace,
    WorkspaceLocation,
    WorkspaceMismatchError,
    WorkspaceNotFoundError,
    WorkspaceScopeError,
    WorkspaceState,
    WorkspaceVersionError,
    WorkspaceWarning,
    folder_part,
    new_workspace_id,
)

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


def _workspace(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "id": new_workspace_id(),
        "client_id": new_client_id(),
        "display_name": "Q4 accounts",
        "location": WorkspaceLocation.DEFAULT,
        "folder": "/data/clients/abc/workspaces/def",
        "retention": Retention.KEEP,
        "created_at": NOW,
    }
    data.update(changes)
    return data


def test_workspace_ids_and_folder_part() -> None:
    workspace_id = new_workspace_id()
    assert workspace_id.startswith("ws_")
    assert folder_part(workspace_id) == workspace_id.removeprefix("ws_")
    client_id = new_client_id()
    assert folder_part(client_id) == client_id.removeprefix("client_")
    assert len(folder_part(client_id)) == 32


def test_workspace_model_defaults() -> None:
    workspace = parse_contract(Workspace, _workspace())
    assert workspace.status is RegistryStatus.ACTIVE
    assert workspace.active
    unassigned = parse_contract(Workspace, _workspace(client_id=None))
    assert unassigned.client_id is None


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "client_" + "0" * 32},
        {"display_name": ""},
        {"folder": "relative/path"},
        {"folder": ""},
        {"status": RegistryStatus.ARCHIVED},
        {"retention": "forever"},
        {"extra": 1},
    ],
)
def test_bad_workspaces_are_refused(changes: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        parse_contract(Workspace, _workspace(**changes))


def test_windows_absolute_folder_is_accepted() -> None:
    workspace = parse_contract(Workspace, _workspace(folder="C:\\Data\\ws"))
    assert workspace.folder == "C:\\Data\\ws"


def test_workspace_state() -> None:
    state = parse_contract(
        WorkspaceState,
        {"workspace_id": new_workspace_id(), "client_id": None, "schema_version": 1},
    )
    assert state.client_id is None
    with pytest.raises(ContractError):
        parse_contract(
            WorkspaceState,
            {"workspace_id": new_workspace_id(), "client_id": None, "schema_version": 0},
        )


def test_enums() -> None:
    assert {s.value for s in VolumeStatus} == {"encrypted", "not_encrypted", "unknown"}
    assert {w.value for w in WorkspaceWarning} == {
        "volume_not_confirmed_encrypted",
        "custom_location_visible",
    }


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (WorkspaceNotFoundError(), "workspace_not_found"),
        (WorkspaceScopeError(), "workspace_scope"),
        (WorkspaceMismatchError(), "workspace_mismatch"),
        (WorkspaceVersionError(2, 1), "workspace_version"),
        (ArtifactNotFoundError(), "artifact_not_found"),
        (ArtifactExistsError(), "artifact_exists"),
        (ArtifactIntegrityError(), "artifact_integrity"),
    ],
)
def test_errors_have_codes_and_no_names(error: DataLoaderError, code: str) -> None:
    assert error.code == code
    assert "ws_" not in str(error)
    assert "client_" not in str(error)


def test_scope_error_reads_like_not_found() -> None:
    assert str(WorkspaceScopeError()) == str(WorkspaceNotFoundError())
