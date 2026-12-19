"""INT-062: the Map page in the Dec 15 visual standard (mockup 06 and the review's notes)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFrame,
    QLabel,
    QPushButton,
    QStyleOptionViewItem,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.mapping_page import HEADERS, TONE_ROLE, MapDelegate, MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.gui.harness.services import FakeServices
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Workbench) -> MappingPage:
    session = TargetSession(schema=Schema())
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    made = MappingPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.table.id)
    made._object.setEditText("Account")
    made._object.activated.emit(0)
    made._external.setCurrentText("Legacy_Key__c")
    made._external.activated.emit(0)
    made._suggest.click()
    made.show()
    qtbot.waitExposed(made)
    return made


def find[W: QWidget](page: QWidget, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _row(page: MappingPage, source: str) -> int:
    grid = page._grid
    return next(r for r in range(grid.rowCount()) if grid.item(r, 0).text() == source)


def test_the_title_row_has_the_mark_and_one_primary_action(page: MappingPage) -> None:
    mark = find(page, QLabel, "mapMark")
    assert mark.property("pageMark") is True
    assert find(page, QLabel, "mapTitle").property("role") == "pageTitle"
    title_row = find(page, QWidget, "mapTitleRow")
    for name in ("mapSaved", "mapImport", "mapSave"):
        assert title_row.isAncestorOf(find(page, QWidget, name)), name
    primaries = [b for b in page.findChildren(QPushButton) if b.property("primary") is True]
    assert [b.objectName() for b in primaries] == ["mapSave"]
    assert "Account" in find(page, QLabel, "mapBanner").text()


def test_the_target_sits_on_one_line_in_a_card(page: MappingPage) -> None:
    card = find(page, QFrame, "mapHeader")
    assert card.property("panel") is True
    centers = []
    for name in ("mapTable", "mapArrow", "mapObject", "mapOperation", "mapExternalId"):
        widget = find(page, QWidget, name)
        assert card.isAncestorOf(widget), name
        centers.append(widget.mapTo(card, widget.rect().center()).y())
    assert max(centers) - min(centers) <= 4


def test_the_grid_has_the_studio_columns(page: MappingPage) -> None:
    grid = page._grid
    assert HEADERS == (
        "Source column",
        "Salesforce field",
        "Match parent by",
        "Confidence",
        "Status",
    )
    assert [grid.horizontalHeaderItem(i).text() for i in range(grid.columnCount())] == list(HEADERS)
    card = find(page, QFrame, "mapGridCard")
    for name in ("mapGridTitle", "mapSuggest", "mapChips", "mapGrid", "mapReviewNote"):
        assert card.isAncestorOf(find(page, QWidget, name)), name
    assert isinstance(grid.itemDelegate(), MapDelegate)


def test_each_row_carries_a_status_chip_and_its_confidence(page: MappingPage) -> None:
    grid = page._grid
    tier = _row(page, "Tier")
    assert grid.item(tier, 4).text() == "Review"
    assert grid.item(tier, 4).data(TONE_ROLE) == "warning"
    assert grid.item(tier, 3).text() == "High · 100%"
    assert grid.item(tier, 4).toolTip() == "Suggested: review it"
    fax = _row(page, "Fax")
    assert grid.item(fax, 1).text() == "Not mapped"
    assert grid.item(fax, 4).text() == "Excluded"
    assert grid.item(fax, 4).data(TONE_ROLE) == "neutral"
    assert grid.item(fax, 3).text() == ""


def test_the_summary_line_counts_and_names_what_is_missing(page: MappingPage) -> None:
    assert page._chips.text() == "0 mapped · 2 to review · 4 excluded · Name has no column"
    page._grid.selectRow(_row(page, "Company"))
    page._target.setCurrentText("Name")
    page._target.activated.emit(0)
    assert page._chips.text().startswith("1 mapped · 2 to review · 3 excluded")


def test_the_inspector_changes_with_the_row(page: MappingPage) -> None:
    inspector = find(page, QFrame, "mapInspector")
    assert 280 <= inspector.width() <= 340
    chip = find(page, QLabel, "mapInspectorChip")
    page._grid.selectRow(_row(page, "Tier"))
    assert (chip.text(), chip.property("chip")) == ("Review", "warning")
    assert page._fact_title.text() == "Tier__c"
    assert find(page, QLabel, "mapRoute").text() == "Tier → Tier__c"
    assert find(page, QLabel, "mapMatched").text() == "API name · High · 100%"
    assert "Save waits" in find(page, QLabel, "mapKind").text()
    labels = [
        find(page, QLabel, f"mapFactLabel_{i}").text()
        for i in range(2)
        if page.findChild(QLabel, f"mapFactLabel_{i}") is not None
    ]
    assert labels == ["Label", "Type"]
    assert find(page, QLabel, "mapFactValue_1").text() == "picklist"
    page._grid.selectRow(_row(page, "Fax"))
    assert (chip.text(), chip.property("chip")) == ("Excluded", "neutral")
    assert find(page, QLabel, "mapRoute").text() == "Fax → Not mapped"
    assert "left out of the load" in find(page, QLabel, "mapKind").text()
    assert not find(page, QLabel, "mapMatched").isVisible()


def test_no_row_picked_says_how_to_start(page: MappingPage) -> None:
    page._grid.clearSelection()
    assert page._fact_title.text() == "Details"
    assert not find(page, QLabel, "mapInspectorChip").isVisible()


def test_a_lookup_row_says_what_it_points_to(page: MappingPage) -> None:
    page._grid.selectRow(_row(page, "Parent Key"))
    page._target.setCurrentText("ParentId")
    page._target.activated.emit(0)
    row = _row(page, "Parent Key")
    assert page._grid.item(row, 4).text() == "Lookup"
    page._grid.selectRow(row)
    assert "Account" in find(page, QLabel, "mapKind").text()


def test_checks_show_with_a_readiness_mark(page: MappingPage) -> None:
    mark = find(page, QLabel, "mapChecksMark")
    assert mark.property("inlineIcon") is True
    assert mark.property("iconName") in {"circle-check", "triangle-alert", "circle-help", "x"}
    assert page._checks.text()


def test_not_mapped_is_drawn_in_the_secondary_color_of_the_skin(page: MappingPage) -> None:
    page.set_skin(SKINS[SkinId.DARK])
    delegate = page._grid.itemDelegate()
    assert isinstance(delegate, MapDelegate)
    index = page._grid.model().index(_row(page, "Fax"), 1)
    option = QStyleOptionViewItem()
    delegate.initStyleOption(option, index)
    muted = SKINS[SkinId.DARK].tokens.muted
    assert option.palette.color(QPalette.ColorRole.Text).name() == muted.lower()
    assert delegate.skin().id is SkinId.DARK


def test_the_context_pane_steps_aside_on_map(qtbot: QtBot, fake_services: FakeServices) -> None:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.set_theme(Theme.STANDARD)

    def target(_environment_id: str, _sign_in: bool) -> TargetSession | None:
        return None

    window = MainWindow(
        shell, mapping=MappingPresenter(fake_services.mappings, fake_services.previews, target)
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    assert context.isVisible()
    window.go("map")
    assert not context.isVisible()
    page = window.findChild(MappingPage)
    assert page is not None
    delegate = page._grid.itemDelegate()
    assert isinstance(delegate, MapDelegate)
    assert delegate.skin().id is SkinId.STANDARD
    window.go("home")
    assert context.isVisible()
    window.close()
    shell.shutdown()


def test_a_picked_row_survives_a_refresh(page: MappingPage) -> None:
    row = _row(page, "Tier")
    page._grid.selectRow(row)
    page.refresh()
    assert page._grid.currentRow() == row or page._grid.selectedItems()[0].row() == row
    assert find(page, QComboBox, "mapTarget").isEnabled()
