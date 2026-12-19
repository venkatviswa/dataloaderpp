"""INT-057: Home, the header and the status bar in the Dec 15 look, through real widgets.

Home leads with the workspace to carry on (Continue working, with the six steps and one
Resume button), then the recent list with each workspace's progress in words, then Quick
offline import as its own card. The rules live in the presenter and ``ui/home_view.py``
(tests/unit/test_ui_home_view.py, tests/unit/test_ui_home_presenter.py); these tests check
the wiring and the look's parts.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QTableWidget, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import theme as theme_module
from dataloaderpp.ui.data_view import DataPresenter
from dataloaderpp.ui.home_view import StepState
from dataloaderpp.ui.home_widgets import StepTracker, TrackerColors
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, blend, card_muted, card_tint, contrast_ratio
from tests.gui.conftest import wait_for_import
from tests.gui.harness.services import FakeServices

CSV = "Name;Phone;City\nNorthwind Traders;555-0100;Seattle\nContoso;555-0101;Austin\n"


@pytest.fixture
def presenter(fake_services: FakeServices) -> Iterator[ShellPresenter]:
    registry = fake_services.registry
    acme = registry.create_client("Acme Synthetic")
    shell = ShellPresenter(
        registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
        tables=fake_services.mappings,
        imports=fake_services.imports,
    )
    shell.select_client(acme.id)
    yield shell
    shell.shutdown()


@pytest.fixture
def window(qtbot: QtBot, presenter: ShellPresenter, fake_services: FakeServices) -> MainWindow:
    win = MainWindow(presenter, data=DataPresenter(fake_services.previews, fake_services.profiles))
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    return win


@pytest.fixture
def accounts(tmp_path: Path) -> Path:
    path = tmp_path / "Accounts Q4.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


def find[T](root: QWidget, kind: type[T], name: str) -> T:
    widget = root.findChild(kind, name)
    assert widget is not None, name
    return widget


def primaries(root: QWidget) -> list[str]:
    return [
        b.objectName()
        for b in root.findChildren(QPushButton)
        if b.property("primary") and not b.isHidden()
    ]


def test_home_opens_on_the_title_and_the_client(window: MainWindow) -> None:
    assert find(window, QLabel, "homeTitle").text() == "Workspaces"
    assert find(window, QLabel, "homeSubtitle").text() == "Acme Synthetic"
    # Nothing to carry on yet: no Continue working card, a short hint in the recent card.
    assert find(window, QFrame, "continueCard").isHidden()
    assert find(window, QLabel, "recentHint").isHidden() is False


def test_new_workspace_is_the_one_primary_action_of_the_header(window: MainWindow) -> None:
    actions = find(window, QWidget, "homeActions")
    assert primaries(actions) == ["newButton"]


def test_quick_offline_import_imports_opens_and_shows_the_data(
    qtbot: QtBot,
    window: MainWindow,
    presenter: ShellPresenter,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    card = find(window, QFrame, "quickImportCard")
    button = find(card, QPushButton, "quickImportButton")
    assert button.isEnabled()
    assert button.text() == "Choose file…"
    monkeypatch.setattr(window, "ask_file", lambda: accounts)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    wait_for_import(qtbot, window)
    assert presenter.open_workspace_name == "Accounts Q4"
    assert window.current_page() == "data"
    assert "Imported 2 rows" in window.statusBar().currentMessage()


def test_a_cancelled_file_choice_does_nothing(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "ask_file", lambda: None)
    qtbot.mouseClick(find(window, QPushButton, "quickImportButton"), Qt.MouseButton.LeftButton)
    assert presenter.recents() == []
    assert window.current_page() == "home"


def test_a_refused_file_says_why_and_stays_home(
    qtbot: QtBot,
    window: MainWindow,
    presenter: ShellPresenter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = tmp_path / "Empty.csv"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(window, "ask_file", lambda: empty)
    qtbot.mouseClick(find(window, QPushButton, "quickImportButton"), Qt.MouseButton.LeftButton)
    wait_for_import(qtbot, window)
    assert window.current_page() == "home"
    assert presenter.open_workspace_id is None
    assert window.statusBar().currentMessage() != ""


def test_continue_working_shows_the_steps_and_resumes(
    qtbot: QtBot, window: MainWindow, presenter: ShellPresenter, accounts: Path
) -> None:
    presenter.quick_import(accounts)
    window.refresh()
    card = find(window, QFrame, "continueCard")
    assert card.isHidden() is False
    assert find(card, QLabel, "continueName").text() == "Accounts Q4"
    assert find(card, QLabel, "continueMeta").text() == "Imported table · 2 rows · 3 columns"
    tracker = find(card, StepTracker, "stepTracker")
    assert tracker.states() == (StepState.DONE, StepState.CURRENT) + (StepState.TODO,) * 4
    assert tracker.accessibleDescription().startswith("Import done; Profile is next")
    assert "Profile is next" in tracker.toolTip()
    resume = find(card, QPushButton, "resumeButton")
    assert resume.text() == "Resume Profile"
    assert primaries(card) == ["resumeButton"]
    qtbot.mouseClick(resume, Qt.MouseButton.LeftButton)
    assert window.current_page() == "profile"


def test_recent_rows_show_progress_and_which_is_open(
    window: MainWindow, presenter: ShellPresenter, accounts: Path
) -> None:
    presenter.quick_import(accounts)
    presenter.create_workspace("Empty one")
    window.refresh()
    table = find(window, QTableWidget, "recentTable")
    assert [table.horizontalHeaderItem(c).text() for c in range(4)] == [
        "Workspace",
        "Last opened",
        "Datasets",
        "State",
    ]
    assert table.item(0, 0).text() == "Accounts Q4"
    assert table.item(0, 1).text() == "Open now"
    assert table.item(0, 2).text() == "2"
    assert table.item(0, 3).text() == "In progress"


def test_state_words_are_colored_and_the_list_fits_its_rows(
    window: MainWindow, presenter: ShellPresenter, accounts: Path
) -> None:
    presenter.quick_import(accounts)
    empty = presenter.create_workspace("Empty one")
    presenter.open_workspace(empty.workspace_id)
    window.refresh()
    table = find(window, QTableWidget, "recentTable")
    tokens = window.skin.tokens
    words = {table.item(r, 3).text(): table.item(r, 3) for r in range(table.rowCount())}
    assert set(words) == {"In progress", "Empty"}, words.keys()
    assert words["In progress"].foreground().color() == QColor(tokens.accent)
    assert words["Empty"].foreground().color() == QColor(tokens.muted)
    # Two rows fit, so the list keeps its smallest height rather than filling the page.
    assert table.height() == 168


@pytest.mark.parametrize("skin_id", list(SkinId), ids=lambda s: s.value)
def test_home_colors_keep_their_contrast(skin_id: SkinId) -> None:
    skin = SKINS[skin_id]
    t = skin.tokens
    panel = blend(t.panel, t.panel_alpha, t.window)
    card = card_tint(skin)  # the Continue working card
    for word in (t.accent, t.success, t.muted):
        assert contrast_ratio(word, panel) >= 4.5
    for text in (t.text, card_muted(skin), t.accent):
        assert contrast_ratio(text, card) >= 4.5
    colors = TrackerColors.for_skin(skin)
    assert contrast_ratio(colors.muted, card) >= 4.5
    # The tracker's to-do circles are graphics on the card: 3:1.
    assert contrast_ratio(colors.border, card) >= 3
    assert contrast_ratio(colors.success, card) >= 3
    assert contrast_ratio(colors.accent, card) >= 3


def test_details_pane_shows_progress_and_the_newest_table(
    window: MainWindow, presenter: ShellPresenter, accounts: Path
) -> None:
    presenter.quick_import(accounts)
    window.refresh()
    find(window, QTableWidget, "recentTable").selectRow(0)
    assert find(window, QLabel, "detailsProgress").text() == "1 of 6 steps done · next: Profile"
    assert find(window, QLabel, "detailsTable").text() == "Imported table · 2 rows · 3 columns"


def test_header_carries_the_product_mark(window: MainWindow) -> None:
    assert find(window, QLabel, "productMark").text() == "DataLoader++"


def test_header_buttons_are_quiet_but_take_focus(window: MainWindow) -> None:
    for name in ("environmentToggle", "workspaceButton", "activityButton", "helpButton"):
        button = find(window, QWidget, name)
        assert button.property("headerAction") is True
        assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus


def test_status_bar_names_the_open_workspace(
    window: MainWindow, presenter: ShellPresenter, accounts: Path
) -> None:
    status = find(window, QLabel, "statusWorkspace")
    assert status.text() == "No workspace open"
    presenter.quick_import(accounts)
    window.refresh()
    assert status.text() == "Acme Synthetic · Accounts Q4"


@pytest.mark.parametrize("skin_id", list(SkinId), ids=lambda s: s.value)
def test_the_theme_repaints_the_tracker_in_each_skin(
    window: MainWindow, presenter: ShellPresenter, accounts: Path, skin_id: SkinId
) -> None:
    presenter.quick_import(accounts)
    window.refresh()
    skin = SKINS[skin_id]
    theme_module.apply_to(window, skin)
    tracker = find(window, StepTracker, "stepTracker")
    assert tracker.colors() == TrackerColors.for_skin(skin)
    assert find(window, QLabel, "quickImportIcon").pixmap().isNull() is False


def test_home_uses_inter(window: MainWindow) -> None:
    assert find(window, QWidget, "page_home").font().families()[0] == "Inter"


def test_without_the_import_service_the_card_says_so(
    qtbot: QtBot, fake_services: FakeServices
) -> None:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    try:
        win = MainWindow(shell)
        qtbot.addWidget(win)
        button = find(win, QPushButton, "quickImportButton")
        assert button.isEnabled() is False
        assert "import" in button.toolTip().lower()
    finally:
        shell.shutdown()
