"""INT-086: every step page leads on with one Continue in the same place, and a step opened
before the work it needs says what is missing (§3.2, GUI-01, GUI-04)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.prepare_page import PreparePage
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.prepare_widgets import ColumnList
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.gui.harness.services import FakeServices

CSV = b"Legacy Key,Company\nA-1, Acme \nA-2,Globex\n"


def _presenter(fake_services: FakeServices) -> tuple[ShellPresenter, str, str]:
    registry = fake_services.registry
    client = registry.create_client("Acme Synthetic")
    presenter = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    presenter.select_client(client.id)
    workspace = presenter.create_workspace("Q4").workspace_id
    return presenter, workspace, client.id


@pytest.fixture
def shell(fake_services: FakeServices, tmp_path: Path) -> Iterator[ShellPresenter]:
    presenter, workspace, client = _presenter(fake_services)
    source = tmp_path / "accounts.csv"
    source.write_bytes(CSV)
    fake_services.imports.import_csv(workspace, source, CsvOptions(), active_client=client)
    presenter.open_workspace(workspace)
    yield presenter
    presenter.shutdown()


@pytest.fixture
def empty_shell(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    presenter, workspace, _client = _presenter(fake_services)
    presenter.open_workspace(workspace)
    yield presenter
    presenter.shutdown()


def _window(qtbot: QtBot, shell: ShellPresenter, s: FakeServices) -> MainWindow:
    def target(_environment_id: str, _sign_in: bool) -> TargetSession | None:
        return None

    win = MainWindow(
        shell,
        data=DataPresenter(s.previews, s.profiles),
        prepare=PreparePresenter(s.previews, s.recipes),
        mapping=MappingPresenter(s.mappings, s.previews, target),
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.refresh()
    return win


@pytest.fixture
def window(qtbot: QtBot, shell: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    return _window(qtbot, shell, fake_services)


@pytest.fixture
def empty_window(
    qtbot: QtBot, empty_shell: ShellPresenter, fake_services: FakeServices
) -> MainWindow:
    return _window(qtbot, empty_shell, fake_services)


def _continue(window: MainWindow) -> QPushButton:
    button = window.findChild(QPushButton, "stepContinue")
    assert button is not None
    return button


def _footer(window: MainWindow) -> QWidget:
    footer = window.findChild(QWidget, "stepFooter")
    assert footer is not None
    return footer


def _gap(window: MainWindow) -> QWidget:
    bar = window.findChild(QWidget, "stepGap")
    assert bar is not None
    return bar


def _text(window: MainWindow, name: str) -> str:
    label = window.findChild(QLabel, name)
    assert label is not None
    return label.text()


def test_one_continue_sits_in_the_footer_under_every_step_page(window: MainWindow) -> None:
    for key in ("data", "profile", "prepare", "map", "validate"):
        window.go(key)
        footer = _footer(window)
        assert footer.isVisible(), key
        assert _continue(window).parentWidget() is footer, key
        assert len(window.findChildren(QPushButton, "stepContinue")) == 1


def test_the_footer_hides_off_the_steps(window: MainWindow) -> None:
    window.go("home")
    assert not _footer(window).isVisible()
    window.go("settings")
    assert not _footer(window).isVisible()


def test_load_has_no_continue(window: MainWindow) -> None:
    window.go("jobs")
    assert not _continue(window).isVisible()


def test_import_leads_to_profile_once_a_table_is_in(window: MainWindow) -> None:
    # INT-112: with a table open, Import stays the Import step (replace the file or add a
    # table) and leads on to Profile; the Profile key shows the table and leads to Prepare.
    window.go("data")
    button = _continue(window)
    assert button.text() == "Continue to Profile"
    assert button.accessibleName() == "Continue to Profile"
    window.go("profile")
    assert _continue(window).text() == "Continue to Prepare"


def test_continue_is_off_with_the_reason_beside_it(window: MainWindow) -> None:
    window.go("profile")
    button = _continue(window)
    assert button.text() == "Continue to Prepare"
    assert not button.isEnabled()
    assert button.toolTip() == "Run Profile now first."
    assert _text(window, "stepFooterNote") == "Run Profile now first."


def test_prepare_leads_to_map_with_the_prepared_table(window: MainWindow) -> None:
    window.go("prepare")
    page = window.findChild(PreparePage)
    assert page is not None
    assert page.findChild(QPushButton, "continueToMapButton") is None
    button = _continue(window)
    assert button.text() == "Continue to Map"
    page.add_step("trim")
    field = page.findChild(ColumnList, "field_columns")
    assert field is not None
    field.set_picked(["Company"])
    apply = page.findChild(QPushButton, "applyButton")
    assert apply is not None
    apply.click()
    # With a step on screen, Map waits for Replay all (with none, INT-094 leads on).
    assert not button.isEnabled()
    assert button.toolTip() == "Replay all first, so Map gets the prepared rows."
    replay = page.findChild(QPushButton, "replayButton")
    assert replay is not None
    replay.click()
    made = page.presenter.map_table_id()
    assert made is not None
    assert button.isEnabled(), button.toolTip()
    button.click()
    assert window.current_page() == "map"
    mapping = window.findChild(MappingPage)
    assert mapping is not None
    combo = mapping.findChild(QComboBox, "mapTable")
    assert combo is not None
    assert combo.currentData() == made


def test_map_stays_off_until_a_mapping_is_saved(window: MainWindow) -> None:
    window.go("map")
    button = _continue(window)
    assert button.text() == "Continue to Validate"
    assert not button.isEnabled()
    assert button.toolTip().startswith("Save the mapping first.")


def test_validate_opened_early_names_the_missing_mapping(window: MainWindow) -> None:
    window.go("validate")
    bar = _gap(window)
    assert bar.isVisible()
    assert _text(window, "stepGapNote") == "Validate needs a saved mapping."
    go = window.findChild(QPushButton, "stepGapButton")
    assert go is not None
    assert go.text() == "Go to Map"
    go.click()
    assert window.current_page() == "map"
    assert not _gap(window).isVisible()


def test_a_step_with_nothing_missing_shows_no_note(window: MainWindow) -> None:
    for key in ("data", "profile", "prepare", "map"):
        window.go(key)
        assert not _gap(window).isVisible(), key


def test_with_no_table_every_later_step_still_opens_and_says_so(
    empty_window: MainWindow,
) -> None:
    # INT-101: Profile with no table shows the import screen, which is the Import step.
    empty_window.go("profile")
    assert empty_window.current_page() == "profile"
    assert not _continue(empty_window).isEnabled()
    assert _continue(empty_window).toolTip() == "Import a table first."
    for key, step in (("prepare", "Prepare"), ("map", "Map")):
        empty_window.go(key)
        assert empty_window.current_page() == key
        assert _gap(empty_window).isVisible(), key
        assert _text(empty_window, "stepGapNote") == f"{step} needs an imported table."
    go = empty_window.findChild(QPushButton, "stepGapButton")
    assert go is not None
    assert go.text() == "Go to Import"
    go.click()
    assert empty_window.current_page() == "data"
    assert not _continue(empty_window).isEnabled()
    assert _continue(empty_window).toolTip() == "Import a table first."
