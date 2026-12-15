"""INT-031: the Mapping page as laid out in mockup 06 (MAP-01 to MAP-08, GUI-01)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_page import HEADERS, MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema, Tables


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


def _page(qtbot: QtBot, bench: Workbench, *, environment: bool = True) -> MappingPage:
    session = TargetSession(schema=Schema())
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    page = MappingPage(presenter)
    qtbot.addWidget(page)
    page.show_workspace(bench.ws, bench.cid)
    if environment:
        page.set_environment("env-1", "Northwind sandbox")
    return page


def _choose_object(page: MappingPage, name: str = "Account") -> None:
    combo = page._object
    combo.setEditText(name)
    combo.activated.emit(0)


def test_the_grid_has_the_mockup_columns_and_lists_every_source_column(
    qtbot: QtBot, bench: Workbench
) -> None:
    page = _page(qtbot, bench)
    grid = page._grid
    assert [grid.horizontalHeaderItem(i).text() for i in range(grid.columnCount())] == list(HEADERS)
    page.choose_table(bench.table.id)
    sources = [grid.item(r, 0).text() for r in range(grid.rowCount())]
    assert sources == ["Legacy Key", "Company", "Score", "Tier", "Parent Key", "Fax"]
    assert {grid.item(r, 1).text() for r in range(grid.rowCount())} == {"Not mapped"}
    assert not page._save.isEnabled()


def test_auto_suggest_then_save_keeps_a_numbered_version(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    page.choose_table(bench.table.id)
    _choose_object(page)
    assert page._suggest.isEnabled()
    words: list[str] = []
    page.message.connect(words.append)
    page._suggest.click()
    grid = page._grid
    targets = {grid.item(r, 0).text(): grid.item(r, 1).text() for r in range(grid.rowCount())}
    assert targets["Tier"] == "Tier__c"
    assert "to review" in page._chips.text()
    page._operation.setCurrentText("insert")
    page._operation.activated.emit(0)
    assert not page._save.isEnabled()
    assert page._save.toolTip().startswith("Accept or change the")
    for r in range(grid.rowCount()):
        if grid.item(r, 1).text() != "Not mapped":
            grid.selectRow(r)
            assert page._accept.isEnabled()
            page._accept.click()
    saved: list[str] = []
    page.saved.connect(saved.append)
    assert page._save.isEnabled(), page._save.toolTip()
    page._save.click()
    assert saved == ["account-insert"]
    assert words[-1] == "Saved mapping v1."
    assert page._saved.count() == 1


def test_picking_a_row_shows_its_field_facts_and_target(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench)
    page.choose_table(bench.table.id)
    _choose_object(page)
    page._suggest.click()
    page._grid.selectRow(3)
    assert page._fact_title.text() != "Details"
    assert page._target.isEnabled()
    assert page._target.currentText() == "Tier__c"


def test_without_an_environment_the_page_says_so(qtbot: QtBot, bench: Workbench) -> None:
    page = _page(qtbot, bench, environment=False)
    assert "environment" in page._banner.text().lower()
    assert not page._suggest.isEnabled()


def test_import_uses_the_picked_file_and_reports_a_bad_one(
    qtbot: QtBot, bench: Workbench, tmp_path: Path
) -> None:
    page = _page(qtbot, bench)
    page.choose_table(bench.table.id)
    _choose_object(page)
    bad = tmp_path / "broken.sdl"
    bad.write_text("not a mapping line\n", encoding="utf-8")
    page.pick_import_file = lambda: str(bad)  # type: ignore[method-assign]
    words: list[str] = []
    page.message.connect(words.append)
    page._import.click()
    assert words
