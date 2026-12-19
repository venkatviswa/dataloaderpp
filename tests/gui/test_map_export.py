"""INT-117: Map's Export mapping button writes the file the page names, and an .sdl export
asks before leaving anything out. Every name and value is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.core.mapping import Operation
from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from tests.gui.test_map_parent_key import find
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
    presenter.set_object("Account", Operation.INSERT)
    presenter.set_target("Company", "Name")
    made.refresh()
    return made


def test_export_waits_for_a_save(page: MappingPage) -> None:
    button = find(page, QPushButton, "mapExport")
    assert not button.isEnabled()
    assert "Save the mapping first" in button.toolTip()
    find(page, QPushButton, "mapSave").click()
    assert button.isEnabled()


def test_export_writes_the_file_the_page_names(
    page: MappingPage, tmp_path: Path, qtbot: QtBot
) -> None:
    find(page, QPushButton, "mapSave").click()
    out = tmp_path / "accounts.mapping.json"
    page.pick_export_file = lambda name: str(out)  # type: ignore[method-assign]
    with qtbot.waitSignal(page.message) as said:
        find(page, QPushButton, "mapExport").click()
    assert said.args == ["Exported mapping v1 to accounts.mapping.json."]
    assert out.exists()


def test_an_sdl_export_asks_before_leaving_something_out(
    page: MappingPage, tmp_path: Path, bench: Workbench
) -> None:
    page._presenter.set_object("Account", Operation.UPSERT)
    page._presenter.set_external_id("Legacy_Key__c")
    page._presenter.set_target("Legacy Key", "Legacy_Key__c")
    page._presenter.set_target("Company", "Name")
    page.refresh()
    find(page, QPushButton, "mapSave").click()
    out = tmp_path / "accounts.sdl"
    asked: list[str] = []
    page.pick_export_file = lambda name: str(out)  # type: ignore[method-assign]
    page.confirm_left_out = lambda text: asked.append(text) or False  # type: ignore[method-assign]
    find(page, QPushButton, "mapExport").click()
    assert asked
    assert "upsert key" in asked[0]
    assert not out.exists()
    page.confirm_left_out = lambda text: True  # type: ignore[method-assign]
    find(page, QPushButton, "mapExport").click()
    assert "Company=Name" in out.read_text(encoding="latin-1").splitlines()
