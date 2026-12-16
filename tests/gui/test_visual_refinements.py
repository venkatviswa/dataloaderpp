"""Visual refinements before the MVP design freeze (INT-074, §3.2, GUI-01, GUI-05).

Bigger page titles and key numbers, supporting text at 13 px (Load Advisor first), and the
Quick Load approval in two balanced columns under one plain sentence that says what Run
does.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.design.tokens import TextRole, point_size
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.quick_load_page import QuickLoadPage
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, stylesheet
from tests.gui.harness.layout import hosted
from tests.gui.test_jobs_page import Bench, bench  # noqa: F401 - the bench fixture
from tests.gui.test_quick_load_page import _to_run, find
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables
from tests.unit.test_ui_quick_load_view import Setup


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def _body_pt() -> float:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    return app.font().pointSizeF()


def _points(label: QLabel) -> float:
    return label.font().pointSizeF()


def _window(
    qtbot: QtBot, setup: Setup | Bench, tmp_path: Path, **pages: object
) -> tuple[MainWindow, QWidget]:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(setup.client.id)
    shell.open_workspace(setup.workspace.id)
    win = MainWindow(shell, **pages)  # type: ignore[arg-type]
    host = hosted(qtbot, win, (1440, 900))
    win.refresh()
    return win, host  # the caller keeps the host, or the window goes with it


def test_page_titles_and_key_numbers_are_bigger(
    qtbot: QtBot,
    bench: Bench,  # noqa: F811 - the fixture imported above
    tmp_path: Path,
) -> None:
    win, _host = _window(qtbot, bench, tmp_path, jobs=bench.presenter())
    win.go("jobs")
    QApplication.processEvents()
    body = _body_pt()
    title = find(win, QLabel, "jobsPageTitle")
    assert _points(title) == pytest.approx(point_size(TextRole.PAGE_TITLE, body))
    assert _points(title) >= body * 2
    for name in ("jobTileCount_committed", "jobTileCount_failed"):
        count = find(win, QLabel, name)
        assert count.property("role") == "metric", name
        assert _points(count) == pytest.approx(point_size(TextRole.METRIC, body)), name


def test_supporting_text_is_13_px_on_the_advisor(
    qtbot: QtBot, setup: Setup, tmp_path: Path
) -> None:
    advisor = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    win, _host = _window(qtbot, setup, tmp_path, advisor=advisor)
    win.go("advisor")
    QApplication.processEvents()
    body = _body_pt()
    for name in ("advReadOnly", "advDeterminism", "advExportNote", "advCounts"):
        label = find(win, QLabel, name)
        assert _points(label) == pytest.approx(point_size(TextRole.SUPPORTING, body)), name
    assert point_size(TextRole.SUPPORTING, body) > point_size(TextRole.OVERLINE, body)


def _approval(qtbot: QtBot, setup: Setup) -> tuple[QuickLoadPage, QWidget]:
    page = QuickLoadPage(setup.presenter())
    page.setStyleSheet(stylesheet(SKINS[SkinId.STANDARD], base_pt=_body_pt()))
    page.pick_file = lambda: str(setup.clean)  # type: ignore[method-assign]
    host = hosted(qtbot, page, (1440 - 64, 900 - 90))  # the page's room in a 1440x900 window
    _to_run(qtbot, page)
    QApplication.processEvents()
    return page, host


def _left_of(widget: QWidget, page: QWidget) -> int:
    return widget.mapTo(page, widget.rect().topLeft()).x()


def test_the_approval_reads_in_two_balanced_columns(qtbot: QtBot, setup: Setup) -> None:
    page, _host = _approval(qtbot, setup)
    execution = find(page, QLabel, "qlExecution")
    assert execution.isVisible()
    assert execution.text() == (
        "Insert 2 Account rows into NW UAT with REST Collections, in about 1 request."
    )
    left = find(page, QWidget, "qlRunLeft")
    right = find(page, QWidget, "qlRunRight")
    assert left.isVisible()
    assert right.isVisible()
    # Balanced: neither column is more than a fifth wider than the other.
    assert max(left.width(), right.width()) <= 1.2 * min(left.width(), right.width())
    assert _left_of(right, page) > _left_of(left, page)
    # What runs on the left; what guards it and the approval on the right, Run last.
    for name in ("qlSummary", "qlSettings"):
        assert left.isAncestorOf(find(page, QWidget, name)), name
    for name in ("qlSafeguards", "qlApprove"):
        assert right.isAncestorOf(find(page, QWidget, name)), name
    typed = find(page, QLineEdit, "qlTyped")
    run = find(page, QPushButton, "qlRun")
    assert right.isAncestorOf(typed)
    assert right.isAncestorOf(run)
    assert run.mapTo(page, run.rect().topLeft()).y() > typed.mapTo(page, typed.rect().topLeft()).y()


def test_load_settings_read_at_supporting_size(qtbot: QtBot, setup: Setup) -> None:
    page, _host = _approval(qtbot, setup)
    setting = find(page, QLabel, "qlSetting_0")
    assert _points(setting) == pytest.approx(point_size(TextRole.SUPPORTING, _body_pt()))
