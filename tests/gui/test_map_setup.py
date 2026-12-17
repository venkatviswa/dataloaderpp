"""INT-105: Map's setup with labels and an empty start (board 22, "Good with mockups").

Venkat's hand test, Dec 17, on Map: four boxes in a row with no labels, the last after a bare
"on", and with no object picked the page showed empty field lists and an empty Details panel.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QListWidget, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
from tests.unit._workbench import Workbench
from tests.unit.test_mapping_view import Schema, Tables

LABELS = {
    "mapTable": "Table",
    "mapObject": "Salesforce object",
    "mapOperation": "Operation",
    "mapExternalId": "Match rows on",
}


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Workbench]:
    b = Workbench(tmp_path)
    yield b
    b.close()


@pytest.fixture
def page(qtbot: QtBot, bench: Workbench) -> MappingPage:
    """A table chosen and no object yet, as Venkat first saw Map."""
    session = TargetSession(schema=Schema())
    presenter = MappingPresenter(bench.mappings, Tables(bench), lambda env, sign_in: session)
    made = MappingPage(presenter)
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.table.id)
    made.show()
    qtbot.waitExposed(made)
    return made


def _find[W: QWidget](root: QWidget, kind: type[W], name: str) -> W:
    child = root.findChild(kind, name)
    assert child is not None, name
    return child


def _pick_object(page: MappingPage) -> None:
    page._object.setEditText("Account")
    page._object.activated.emit(0)


def test_each_setup_box_has_a_label(page: MappingPage) -> None:
    for name, text in LABELS.items():
        box = _find(page, QComboBox, name)
        label = next(
            (lab for lab in page.findChildren(QLabel) if lab.buddy() is box),
            None,
        )
        assert label is not None, name
        assert label.text() == text
        assert label.isVisible()
        assert (
            label.mapTo(page, label.rect().bottomLeft()).y()
            <= box.mapTo(page, box.rect().topLeft()).y()
        )
    assert page.findChild(QLabel, "mapOn") is None


def test_with_no_object_the_page_says_where_to_start(page: MappingPage) -> None:
    start = _find(page, QWidget, "mapStart")
    assert start.isVisible()
    assert _find(start, QLabel, "mapStartTitle").text() == "Pick a Salesforce object to start"
    columns = _find(start, QListWidget, "mapStartColumns")
    assert columns.count() == len(page.presenter.rows) > 0
    assert _find(page, QPushButton, "mapSuggest").isEnabled() is False
    assert _find(page, QComboBox, "mapObject").property("start") is True
    assert _find(page, QWidget, "mapViewTabs").isVisible() is False


def test_pick_an_object_opens_the_object_box(
    page: MappingPage, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[bool] = []
    monkeypatch.setattr(page._object, "showPopup", lambda: opened.append(True))
    _find(page, QPushButton, "mapPickObject").click()
    assert opened == [True]
    assert page._object.hasFocus() or page._object.lineEdit().hasFocus()


def test_match_rows_on_waits_for_the_object(page: MappingPage) -> None:
    external = _find(page, QComboBox, "mapExternalId")
    assert external.isEnabled() is False
    assert external.placeholderText() == "An External ID field, after the object"


def test_details_wait_for_an_object(page: MappingPage) -> None:
    assert _find(page, QWidget, "mapInspector").isVisible() is False
    _pick_object(page)
    assert _find(page, QWidget, "mapInspector").isVisible()
    assert _find(page, QWidget, "mapStart").isVisible() is False
    assert _find(page, QWidget, "mapViewTabs").isVisible()
    assert _find(page, QComboBox, "mapObject").property("start") is False
