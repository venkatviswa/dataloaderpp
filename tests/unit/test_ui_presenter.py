"""INT-012: the shell presenter, the desktop shell's only link to the services (GUI-01).

It runs here without widgets, over the real services in a throwaway data folder, so the
rules the shell shows (recents per active client, Remember recents, preferences saved
through the INT-008 store) are tested where they live.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.bootstrap import build_cli_services, workspace_services
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.preferences import Preferences, Theme
from dataloaderpp.ui.presenter import (
    UNASSIGNED,
    ClientChoice,
    DiskState,
    ShellPresenter,
    disk_text,
)


class World:
    def __init__(self, data_dir: Path) -> None:
        self.env = {**os.environ, "DLPP_DATA_DIR": str(data_dir)}
        self.env.pop("DLPP_APPEARANCE_THEME", None)
        self.store = build_cli_services(self.env).preferences


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path / "data")


@pytest.fixture
def shell(world: World) -> Iterator[ShellPresenter]:
    with workspace_services(world.env) as (registry, workspaces):
        acme = registry.create_client("Acme Synthetic")
        registry.create_client("Globex Synthetic")
        presenter = ShellPresenter(
            registry,
            workspaces,
            world.store,
            loaded=world.store.load().preferences,
            environ=world.env,
        )
        presenter.select_client(acme.id)
        yield presenter
        presenter.shutdown()


def client_id(shell: ShellPresenter, label: str) -> str | None:
    return next(c.client_id for c in shell.clients() if c.label == label)


def test_clients_are_listed_with_unassigned_last(shell: ShellPresenter) -> None:
    labels = [c.label for c in shell.clients()]
    assert labels == ["Acme Synthetic", "Globex Synthetic", UNASSIGNED]
    assert shell.clients()[-1] == ClientChoice(None, UNASSIGNED)


def test_breadcrumb_names_the_active_client_and_says_not_connected(
    shell: ShellPresenter,
) -> None:
    assert shell.active_label() == "Acme Synthetic"
    assert shell.breadcrumb() == "Acme Synthetic / No org selected / No environment"
    shell.select_client(None)
    assert shell.breadcrumb() == "Unassigned / Offline workspaces"


def test_new_workspace_belongs_to_the_active_client(shell: ShellPresenter) -> None:
    row = shell.create_workspace("Q4 cleanup")
    assert row.name == "Q4 cleanup"
    assert row.datasets == 0
    assert row.state == "Closed"
    details = shell.details(row.workspace_id)
    assert details.client == "Acme Synthetic"
    assert details.retention == "Keep files"
    assert details.opened == "Never"


def test_open_records_a_recent_for_the_active_client_only(shell: ShellPresenter) -> None:
    row = shell.create_workspace("Q4 cleanup")
    assert shell.recents() == []
    opened = shell.open_workspace(row.workspace_id)
    assert opened.state == "Open"
    recents = shell.recents()
    assert [r.name for r in recents] == ["Q4 cleanup"]
    assert recents[0].opened != ""
    shell.select_client(client_id(shell, "Globex Synthetic"))
    assert shell.recents() == []


def test_opening_another_workspace_closes_the_first(shell: ShellPresenter) -> None:
    first = shell.create_workspace("First")
    second = shell.create_workspace("Second")
    shell.open_workspace(first.workspace_id)
    shell.open_workspace(second.workspace_id)
    assert shell.open_workspace_id == second.workspace_id
    assert shell.open_workspace_name == "Second"
    states = {r.name: r.state for r in shell.recents()}
    assert states == {"First": "Closed", "Second": "Open"}


def test_disk_state_starts_unchecked_and_is_set_by_open(shell: ShellPresenter) -> None:
    assert shell.disk_state is DiskState.NOT_CHECKED
    row = shell.create_workspace("Q4 cleanup")
    shell.open_workspace(row.workspace_id)
    # The cloud and CI machines have no confirmed disk encryption.
    assert shell.disk_state is DiskState.NOT_CONFIRMED


def test_disk_text_never_relies_on_color() -> None:
    assert disk_text(DiskState.NOT_CHECKED) == "Disk encryption: not checked yet"
    assert disk_text(DiskState.NOT_CONFIRMED) == "Warning: disk encryption not detected"
    assert disk_text(DiskState.CONFIRMED) == "Disk encryption detected"


def test_unassigned_workspaces_and_assigning_one(shell: ShellPresenter) -> None:
    acme = shell.active_client
    shell.select_client(None)
    loose = shell.create_workspace("Loose import")
    shell.select_client(acme)
    assert [r.name for r in shell.unassigned()] == ["Loose import"]
    assert shell.details(loose.workspace_id).client == UNASSIGNED
    assert acme is not None
    shell.assign(loose.workspace_id, acme)
    assert shell.unassigned() == []
    assert shell.details(loose.workspace_id).client == "Acme Synthetic"


def test_an_unassigned_workspace_opens_from_a_client_page(shell: ShellPresenter) -> None:
    acme = shell.active_client
    shell.select_client(None)
    loose = shell.create_workspace("Loose import")
    shell.select_client(acme)
    shell.open_workspace(loose.workspace_id)
    assert shell.open_workspace_id == loose.workspace_id
    assert shell.recents() == []
    shell.select_client(None)
    assert [r.name for r in shell.recents()] == ["Loose import"]


def test_another_clients_workspace_is_refused(shell: ShellPresenter) -> None:
    row = shell.create_workspace("Acme only")
    shell.select_client(client_id(shell, "Globex Synthetic"))
    with pytest.raises(DataLoaderError):
        shell.details(row.workspace_id)
    with pytest.raises(DataLoaderError):
        shell.open_workspace(row.workspace_id)


def test_remember_recents_off_records_nothing(shell: ShellPresenter) -> None:
    assert shell.remember_recents() is True
    shell.set_remember_recents(enabled=False)
    assert shell.remember_recents() is False
    row = shell.create_workspace("Q4 cleanup")
    shell.open_workspace(row.workspace_id)
    assert shell.recents() == []


def test_clear_recents_for_this_client_and_for_all(shell: ShellPresenter) -> None:
    acme = shell.active_client
    shell.open_workspace(shell.create_workspace("A").workspace_id)
    globex = client_id(shell, "Globex Synthetic")
    shell.select_client(globex)
    shell.open_workspace(shell.create_workspace("G").workspace_id)
    assert shell.clear_recents() == 1
    assert shell.recents() == []
    shell.select_client(acme)
    assert len(shell.recents()) == 1
    assert shell.clear_all_recents() == 1
    assert shell.recents() == []


def test_theme_is_saved_to_preferences_toml(shell: ShellPresenter, world: World) -> None:
    assert shell.theme is Theme.SYSTEM
    assert shell.set_theme(Theme.GLASS) is Theme.GLASS
    assert world.store.load().preferences.appearance.theme is Theme.GLASS
    assert 'theme = "glass"' in world.store.path.read_text(encoding="utf-8")


def test_environment_variable_wins_over_the_file(world: World) -> None:
    env = {**world.env, "DLPP_APPEARANCE_THEME": "dark"}
    with workspace_services(env) as (registry, workspaces):
        shell = ShellPresenter(registry, workspaces, world.store, loaded=Preferences(), environ=env)
        shell.set_theme(Theme.GLASS)
        assert shell.theme is Theme.DARK
        assert shell.theme_from_environment is True
        assert world.store.load().preferences.appearance.theme is Theme.GLASS


def test_window_geometry_round_trips(shell: ShellPresenter, world: World) -> None:
    assert shell.window_state() == (None, None)
    shell.save_window(b"\x01\x02geometry", b"\x03state")
    assert shell.window_state() == (b"\x01\x02geometry", b"\x03state")
    saved = world.store.load().preferences.window
    assert saved.geometry == base64.b64encode(b"\x01\x02geometry").decode("ascii")


def test_oversized_window_state_is_not_saved(shell: ShellPresenter, world: World) -> None:
    shell.save_window(b"g" * 20_000, b"s")
    assert shell.window_state() == (None, None)
    assert not world.store.path.exists()


def test_reset_preferences_resets_preferences_only(shell: ShellPresenter, world: World) -> None:
    shell.open_workspace(shell.create_workspace("Kept").workspace_id)
    shell.set_theme(Theme.DARK)
    assert shell.reset_preferences() is True
    assert not world.store.path.exists()
    assert shell.theme is Theme.SYSTEM
    assert [r.name for r in shell.recents()] == ["Kept"]
    assert shell.reset_preferences() is False


def test_preferences_file_holds_no_names_or_ids(shell: ShellPresenter, world: World) -> None:
    row = shell.create_workspace("Q4 cleanup Acme")
    shell.open_workspace(row.workspace_id)
    shell.set_theme(Theme.HIGH_CONTRAST)
    shell.save_window(b"geometry", b"state")
    text = world.store.path.read_text(encoding="utf-8")
    assert "Acme" not in text
    assert row.workspace_id not in text
    assert str(world.store.path.parent) not in text


def test_shutdown_closes_the_open_workspace(shell: ShellPresenter) -> None:
    row = shell.create_workspace("Q4 cleanup")
    shell.open_workspace(row.workspace_id)
    shell.shutdown()
    assert shell.open_workspace_id is None
    assert shell.open_workspace_name is None
    shell.shutdown()
