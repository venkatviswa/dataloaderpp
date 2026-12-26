"""INT-084: a Help menu with the keyboard shortcuts, the user guide offline, Report a
problem and About (GUI-01, GUI-05).

Venkat, Dec 16 (12:47Z): "Do we need a menu bar with Help about with version , key strokes ,
help documentation etc ? What's the right place to put". He said yes to the proposal at
12:49Z ("Yes let's do"): Help opens from a button on every platform, a Mac also gets the
usual menu bar, and Windows and Linux get no in-window menu bar. Help makes no network
call; Report a problem opens the issues page in the browser only when clicked.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QListWidget,
    QMenu,
    QMenuBar,
    QTableWidget,
    QTextBrowser,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import components, help_view
from dataloaderpp.ui.help_view import GUIDE_PAGES, ISSUES_URL, KEY_SHEET
from dataloaderpp.ui.jobs_page import JobsPage
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.settings_view import InstallInfo
from dataloaderpp.ui.shell import MainWindow
from tests.gui.test_advisor_page import _make as make_advisor
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_mask_page import _make as make_mask
from tests.gui.test_step_strip import shell, window  # noqa: F401 - full-window fixtures
from tests.unit.test_ui_mask_view import Bench as MaskBench

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record what would open in the browser, without opening anything."""
    urls: list[str] = []

    def record(url: QUrl) -> bool:
        urls.append(url.toString())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", record)
    return urls


def _active(qtbot: QtBot, widget: QWidget) -> None:
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)


def _press(qtbot: QtBot, widget: QWidget, key: str) -> None:
    combo = QKeySequence(key)[0]
    qtbot.keyClick(widget, combo.key(), combo.keyboardModifiers())


def _help_menu(win: MainWindow) -> QMenu:
    button = win.findChild(QToolButton, "helpButton")
    assert button is not None
    menu = button.menu()
    assert menu is not None
    return menu


def _action(win: MainWindow, name: str) -> QAction:
    found = win.findChild(QAction, name)
    assert found is not None, name
    return found


def _dialog(win: MainWindow, name: str) -> QDialog:
    found = win.findChild(QDialog, name)
    assert found is not None, name
    return found


def test_the_help_button_opens_the_help_menu(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    menu = _help_menu(window)
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == ["Keyboard shortcuts", "User guide", "Report a problem", "About DataLoader++"]
    button = window.findChild(QToolButton, "helpButton")
    assert button is not None
    assert button.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup


@pytest.mark.parametrize("key", ["F1", "Ctrl+/"])
def test_f1_and_ctrl_slash_show_the_shortcut_sheet(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    key: str,
) -> None:
    _active(qtbot, window)
    _press(qtbot, window, key)
    sheet = _dialog(window, "shortcutSheet")
    qtbot.waitUntil(sheet.isVisible)
    table = sheet.findChild(QTableWidget, "shortcutTable")
    assert table is not None
    shown = {table.item(r, 1).text() for r in range(table.rowCount())}  # type: ignore[union-attr]
    assert components.key_text("Ctrl+0") in shown
    assert components.key_text("Ctrl+S") in shown
    sheet.close()


def test_the_sheet_says_ctrl_is_cmd_on_a_mac_and_lists_the_mouse_too(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
) -> None:
    _action(window, "keyShortcuts").trigger()
    sheet = _dialog(window, "shortcutSheet")
    table = sheet.findChild(QTableWidget, "shortcutTable")
    assert table is not None
    whats = [table.item(r, 2).text() for r in range(table.rowCount())]  # type: ignore[union-attr]
    assert any("Double-click a workspace" in w for w in whats)
    assert any("Drop a CSV, XLSX or Parquet file" in w for w in whats)
    assert "Cmd" in sheet.findChild(QWidget, "shortcutNote").text()  # type: ignore[union-attr]
    sheet.close()


def test_the_sheet_lists_every_key_the_app_binds_and_no_other(
    qtbot: QtBot,
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    bench: Bench,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
) -> None:
    """Every key the app binds, as (the widget or action it belongs to, its keys), is a
    row of the sheet, and every row of the sheet is bound: the two can't drift apart."""
    bound: set[tuple[str, tuple[str, ...]]] = set()
    real_shortcut = components.add_shortcut
    real_key = components.add_key

    def shortcut(button: QAbstractButton, *keys: str, scope: QWidget | None = None) -> None:
        bound.add((button.objectName(), keys))
        real_shortcut(button, *keys, scope=scope)

    def key(
        owner: QWidget, sequence: str, action: Callable[[], object], *, focused: bool = False
    ) -> object:
        bound.add((owner.objectName(), (sequence,)))
        return real_key(owner, sequence, action, focused=focused)

    monkeypatch.setattr(components, "add_shortcut", shortcut)
    monkeypatch.setattr(components, "add_key", key)
    full: MainWindow = request.getfixturevalue("window")
    jobs = JobsPage(bench.presenter())
    qtbot.addWidget(jobs)
    make_advisor(qtbot)
    masks = MaskBench(tmp_path / "mask")
    try:
        make_mask(qtbot, masks)
    finally:
        masks.store.close()
    for action in full.findChildren(QAction):
        if action.objectName().startswith("key") and action.shortcuts():
            bound.add((action.objectName(), tuple(s.toString() for s in action.shortcuts())))
    listed = {(row.owner, row.keys) for row in KEY_SHEET if row.keys}
    assert listed == bound


def test_about_shows_the_version_python_qt_license_and_notices(
    qtbot: QtBot,
    shell: ShellPresenter,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
) -> None:
    info = InstallInfo("9.8.7", tmp_path, tmp_path / "prefs.toml")
    win = MainWindow(shell, install=info)
    qtbot.addWidget(win)
    _action(win, "keyAbout").trigger()
    about = _dialog(win, "aboutDialog")
    text = " ".join(w.text() for w in about.findChildren(QWidget) if hasattr(w, "text"))
    for words in ("9.8.7", "Python", "Qt", "Apache License 2.0", "Operating system"):
        assert words in text, words
    notices = about.findChild(QTextBrowser, "aboutNotices")
    assert notices is not None
    body = notices.toPlainText()
    for words in ("PySide6", "LGPL", "Inter", "SIL Open Font License", "Lucide", "ISC"):
        assert words in body, words
    for library in ("Polars", "DuckDB", "Typer", "openpyxl", "keyring", "truststore"):
        assert library in body, library
    about.close()


def test_the_notices_cover_every_runtime_library() -> None:
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    wanted = [*project["dependencies"], *project["optional-dependencies"]["gui"]]
    body = help_view.notices().lower()
    for spec in wanted:
        name = spec.split(">")[0].split("=")[0].split("[")[0].strip().lower()
        assert name.replace("_", "-") in body.replace("_", "-"), name


def test_the_notice_file_and_the_bundled_copy_match() -> None:
    assert (ROOT / "NOTICE").read_text(encoding="utf-8") == help_view.notices()


def test_the_user_guide_opens_offline_and_follows_its_own_links(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
    opened: list[str],
) -> None:
    _action(window, "keyGuide").trigger()
    guide = _dialog(window, "userGuide")
    pages = guide.findChild(QListWidget, "guidePages")
    text = guide.findChild(QTextBrowser, "guideText")
    assert pages is not None
    assert text is not None
    titles = [pages.item(i).text() for i in range(pages.count())]
    assert titles == [title for title, _ in GUIDE_PAGES]
    assert "Getting started" in text.toPlainText()
    text.anchorClicked.emit(QUrl("FEATURES.md"))
    assert pages.currentItem().text() == "Features"
    assert "Clients, environments and sign-in" in text.toPlainText()
    text.anchorClicked.emit(QUrl("ROADMAP.md"))
    assert pages.currentItem().text() == "Features"
    note = guide.findChild(QWidget, "guideNote")
    assert note is not None
    assert "docs folder" in note.text()  # type: ignore[attr-defined]
    assert opened == []
    text.anchorClicked.emit(QUrl("https://docs.astral.sh/uv/"))
    assert opened == ["https://docs.astral.sh/uv/"]
    guide.close()


def test_the_bundled_guide_matches_the_docs() -> None:
    for _title, name in GUIDE_PAGES:
        assert help_view.guide_text(name) == (ROOT / "docs" / name).read_text(encoding="utf-8"), (
            name
        )


def test_report_a_problem_opens_the_issues_page_only_when_clicked(
    window: MainWindow,  # noqa: F811 - the fixture imported above
    opened: list[str],
) -> None:
    assert opened == []
    _action(window, "keyReport").trigger()
    assert opened == [ISSUES_URL]
    assert ISSUES_URL.startswith("https://github.com/")


def test_about_settings_and_quit_take_their_mac_places(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    assert _action(window, "keyAbout").menuRole() == QAction.MenuRole.AboutRole
    assert _action(window, "keySettings").menuRole() == QAction.MenuRole.PreferencesRole
    assert _action(window, "keyQuit").menuRole() == QAction.MenuRole.QuitRole


def test_the_mac_menu_bar_shares_the_window_keys(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    bar = window.build_menu_bar()
    menus = [a.text() for a in bar.actions()]
    assert menus == ["File", "Go", "Help"]
    go = bar.actions()[1].menu()
    assert go is not None
    names = [a.objectName() for a in go.actions() if not a.isSeparator()]
    assert names[:2] == ["keyHome", "keyStep1"]
    assert "keyNextStep" in names
    window_actions = set(window.actions())
    assert all(a in window_actions for a in go.actions() if not a.isSeparator())
    help_menu = bar.actions()[2].menu()
    assert help_menu is _help_menu(window)


def test_only_a_mac_gets_a_menu_bar(window: MainWindow) -> None:  # noqa: F811 - the fixture imported above
    has_bar = window.findChild(QMenuBar) is not None
    assert has_bar == (sys.platform == "darwin")


def test_window_keys_still_work_as_actions(
    qtbot: QtBot,
    window: MainWindow,  # noqa: F811 - the fixture imported above
) -> None:
    _active(qtbot, window)
    _press(qtbot, window, "Ctrl+3")
    assert window.current_page() == "prepare"
    _press(qtbot, window, "Ctrl+0")
    assert window.current_page() == "home"
