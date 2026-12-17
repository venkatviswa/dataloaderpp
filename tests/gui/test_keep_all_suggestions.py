"""INT-095: Keep all suggestions on Map, and Keep high only when some are below High
(MAP-01, MAP-02, GUI-01)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_page import MappingPage
from dataloaderpp.ui.mapping_view import MappingPresenter, TargetSession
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
    made.resize(1440, 900)
    made.show()
    made.show_workspace(bench.ws, bench.cid)
    made.set_environment("env-1", "Northwind sandbox")
    made.choose_table(bench.table.id)
    made._object.setEditText("Account")
    made._object.activated.emit(0)
    made._operation.setCurrentText("insert")
    made._operation.activated.emit(0)
    return made


def _button(page: MappingPage, name: str) -> QPushButton:
    found = page.findChild(QPushButton, name)
    assert found is not None
    return found


def test_the_keep_buttons_hide_until_suggestions_wait(page: MappingPage) -> None:
    assert not _button(page, "mapKeepAll").isVisible()
    assert not _button(page, "mapKeepHigh").isVisible()


def test_keep_all_shows_the_count_and_turns_save_on(page: MappingPage) -> None:
    page._suggest.click()
    waiting = page.presenter.to_review()
    assert waiting > 0
    keep = _button(page, "mapKeepAll")
    assert keep.isVisible()
    assert keep.text() == f"Keep all {waiting} suggestions"
    assert not page._save.isEnabled()
    words: list[str] = []
    page.message.connect(words.append)
    keep.click()
    assert words == [f"Kept {waiting} suggestions. Save the mapping when it looks right."]
    assert page.presenter.to_review() == 0
    assert not keep.isVisible()
    assert page._save.isEnabled(), page._save.toolTip()


def test_keep_high_only_shows_when_some_are_below_high(page: MappingPage) -> None:
    page._suggest.click()
    suggested = [r for r in page.presenter._state.rows if r.target and r.score is not None]
    for row in suggested:
        row.score = 0.99
    page.refresh()
    assert not _button(page, "mapKeepHigh").isVisible()
    suggested[0].score = 0.5
    page.refresh()
    high = _button(page, "mapKeepHigh")
    assert high.isVisible()
    assert high.text() == f"Keep {len(suggested) - 1} high only"
    high.click()
    assert page.presenter.to_review() == 1
    assert _button(page, "mapKeepAll").text() == "Keep the 1 suggestion"
    assert not high.isVisible()
