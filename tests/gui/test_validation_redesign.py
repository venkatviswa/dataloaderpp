"""INT-063: the Validate page in the Dec 15 visual standard (mockup 07 and the review's notes)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDockWidget, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.grid.bars import DistributionBar
from dataloaderpp.ui.grid.colors import GridColors
from dataloaderpp.ui.mapping_view import TargetSession
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, chip_colors
from dataloaderpp.ui.validation_page import (
    COUNT_ROLE,
    FIELD_ROLE,
    TONE_ROLE,
    IssueDelegate,
    ValidationPage,
)
from dataloaderpp.ui.validation_view import ValidationPresenter
from tests.gui.harness.services import FakeServices
from tests.unit._workbench import Workbench, upsert_mapping
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    b.mappings.save(b.ws, upsert_mapping(), active_client=b.cid)
    yield b
    b.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Workbench) -> ValidationPage:
    session = TargetSession(schema=Schema())
    presenter = ValidationPresenter(
        bench.validation,
        bench.mappings,
        Tables(bench),
        lambda env, sign_in: session,
        bench.exports,
    )
    made = ValidationPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _run(qtbot: QtBot, page: ValidationPage) -> None:
    words: list[str] = []
    page.message.connect(words.append)
    page._run.click()
    qtbot.waitUntil(lambda: not page.busy and any(w.startswith("Checked") for w in words))


def _pick(page: ValidationPage, code: str) -> None:
    lines = page.presenter.issues()
    page._issues.setCurrentRow(next(i for i, line in enumerate(lines) if line.code == code))


def test_the_title_row_has_the_mark_and_run_checks_as_the_one_primary(
    page: ValidationPage,
) -> None:
    mark = find(page, QLabel, "valMark")
    assert mark.property("pageMark") is True
    assert find(page, QLabel, "valTitle").property("role") == "pageTitle"
    primaries = [b.objectName() for b in page.findChildren(QPushButton) if b.property("primary")]
    assert primaries == ["valRun"]
    assert page._exclude.text() == "Exclude affected rows"


def test_tiles_show_an_icon_the_count_and_the_share(qtbot: QtBot, page: ValidationPage) -> None:
    for name in ("ready", "warning", "blocked", "unknown"):
        assert not find(page, QLabel, f"valTileIcon_{name}").pixmap().isNull()
        # INT-106: before a run each tile says so in place of a blank.
        assert find(page, QLabel, f"valTileShare_{name}").text() == "Not checked yet"
    _run(qtbot, page)
    assert find(page, QLabel, "valTileShare_blocked").text() == "66.7% of rows"
    assert find(page, QLabel, "valTileCount_blocked").text() == "4"
    verdict = find(page, QLabel, "valVerdict")
    assert verdict.text() == "4 of 6 rows blocked"
    assert verdict.property("chip") == "danger"


def test_the_quality_bar_follows_the_run(qtbot: QtBot, page: ValidationPage) -> None:
    bar = find(page, DistributionBar, "valDistribution")
    assert bar.segments() == ()
    assert bar.isHidden()
    _run(qtbot, page)
    assert not bar.isHidden()
    tones = [tone for tone, _share in bar.segments()]
    assert tones == ["success", "warning", "danger", "neutral"]
    assert bar.segments()[2][1] == pytest.approx(4 / 6)
    assert "4 blocked" in bar.accessibleDescription()


def test_the_navigator_rows_carry_tone_field_and_count(qtbot: QtBot, page: ValidationPage) -> None:
    _run(qtbot, page)
    assert isinstance(page._issues.itemDelegate(), IssueDelegate)
    first = page._issues.item(0)
    assert first.data(TONE_ROLE) == "danger"
    assert first.data(FIELD_ROLE)
    assert first.data(COUNT_ROLE).endswith(("row", "rows"))
    assert first.text()  # the check's name, also for screen readers


def test_the_offending_cells_are_washed_and_the_others_are_not(
    qtbot: QtBot, page: ValidationPage
) -> None:
    _run(qtbot, page)
    _pick(page, "too_long")
    headers = [page._rows.horizontalHeaderItem(c).text() for c in range(page._rows.columnCount())]
    flagged = headers.index("Company")
    fg, bg = chip_colors(SKINS[SkinId.STANDARD], "danger")
    cell = page._rows.item(0, flagged)
    assert cell.background().color() == QColor(bg)
    assert cell.foreground().color() == QColor(fg)
    assert page._rows.item(0, 0).background().style() == Qt.BrushStyle.NoBrush


def test_exclude_affected_rows_sets_them_aside(qtbot: QtBot, page: ValidationPage) -> None:
    _run(qtbot, page)
    _pick(page, "duplicate_key")
    page._exclude.click()
    assert "2 rows set aside" in page._excluded.text()


def test_the_page_repaints_in_a_new_skin(qtbot: QtBot, page: ValidationPage) -> None:
    _run(qtbot, page)
    _pick(page, "too_long")
    dark = SKINS[SkinId.DARK]
    page.set_skin(dark)
    headers = [page._rows.horizontalHeaderItem(c).text() for c in range(page._rows.columnCount())]
    cell = page._rows.item(0, headers.index("Company"))
    assert cell.background().color() == QColor(chip_colors(dark, "danger")[1])
    delegate = page._issues.itemDelegate()
    assert isinstance(delegate, IssueDelegate)
    assert delegate.skin().id is SkinId.DARK
    bar = find(page, DistributionBar, "valDistribution")
    assert bar.colors() == GridColors.for_skin(dark)


def test_the_window_gives_the_page_its_skin_and_the_context_steps_aside(
    qtbot: QtBot, fake_services: FakeServices
) -> None:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.set_theme(Theme.DARK)

    def target(_environment_id: str, _sign_in: bool) -> TargetSession | None:
        return None

    s = fake_services
    window = MainWindow(
        shell,
        validation=ValidationPresenter(s.validation, s.mappings, s.previews, target, s.exports),
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    window.go("validate")
    assert not context.isVisible()
    page = window.findChild(ValidationPage)
    assert page is not None
    delegate = page._issues.itemDelegate()
    assert isinstance(delegate, IssueDelegate)
    assert delegate.skin().id is SkinId.DARK
    window.close()
    shell.shutdown()
