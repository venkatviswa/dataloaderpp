"""INT-043: the Load Advisor page as laid out in mockup 09, through real widgets: rows,
typed and measured counts, saved mappings, the schema snapshot by default, signing in only
when the snapshot is off (on a worker thread, GUI-04), the exports and the window wiring.
Synthetic only; no request is made."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.models import Operation
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.advisor_page import AdvisorPage
from dataloaderpp.ui.advisor_view import (
    DRAFT_PLAN_REASON,
    READ_ONLY_NOTE,
    RULES_NOTE,
    AdvisorPresenter,
    AdvisorSources,
)
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from tests.unit.test_reconcile_service import Setup
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables


def _make(qtbot: QtBot, sources: FakeSources | None = None) -> tuple[AdvisorPage, list[str]]:
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), sources or FakeSources())
    page = AdvisorPage(presenter)
    qtbot.addWidget(page)
    messages: list[str] = []
    page.message.connect(messages.append)
    page.show_workspace("ws_1", "cl_1")
    page.resize(1280, 760)
    page.show()
    qtbot.waitExposed(page)
    return page, messages


def _find[W: QObject](page: AdvisorPage, kind: type[W], name: str) -> W:
    found = page.findChild(kind, name)
    assert found is not None, name
    return found


def _type_row(page: AdvisorPage, index: int, name: str, records: int) -> None:
    rows = _find(page, QTableWidget, "advRows")
    item = rows.item(index, 0)
    assert item is not None
    item.setText(name)
    spin = rows.cellWidget(index, 1)
    assert isinstance(spin, QSpinBox)
    spin.setValue(records)


def _describe_two(page: AdvisorPage) -> None:
    _type_row(page, 0, "Contact", 500)
    _find(page, QPushButton, "advAdd").click()
    _type_row(page, 1, "Account", 200)


def _wait_for_advice(qtbot: QtBot, page: AdvisorPage) -> None:
    qtbot.waitUntil(lambda: page.presenter.view is not None and not page.busy, timeout=5000)


def _cells(table: QTableWidget, column: int) -> list[str]:
    out: list[str] = []
    for row in range(table.rowCount()):
        item = table.item(row, column)
        out.append(item.text() if item is not None else "")
    return out


def test_the_page_says_it_only_advises_and_draft_plans_wait(qtbot: QtBot) -> None:
    page, messages = _make(qtbot)
    notes = [label.text() for label in page.findChildren(QLabel)]
    assert READ_ONLY_NOTE in notes
    draft = _find(page, QPushButton, "advDraft")
    assert not draft.isEnabled()
    assert draft.toolTip() == DRAFT_PLAN_REASON
    assert not _find(page, QPushButton, "advExportMd").isEnabled()
    assert RULES_NOTE in messages
    assert not _find(page, QCheckBox, "advSnapshot").isEnabled()
    assert _find(page, QLabel, "advTarget").text().startswith("None")


def test_offline_advice_from_typed_counts(qtbot: QtBot) -> None:
    sources = FakeSources()
    page, _messages = _make(qtbot, sources)
    _describe_two(page)
    counts = _find(page, QLabel, "advCounts").text()
    assert "Contact count typed by you" in counts
    _find(page, QPushButton, "advGo").click()
    _wait_for_advice(qtbot, page)
    assert sources.calls == []
    assert _find(page, QLabel, "advMode").text() == "Offline"
    lines = _find(page, QTableWidget, "advLines")
    assert lines.rowCount() > 0
    assert "Load order" in _cells(lines, 0)
    assert all("\nCites " in text for text in _cells(lines, 2))
    assert _find(page, QLabel, "advNotCheckedText").text().startswith("? ")
    assert _find(page, QPushButton, "advExportJson").isEnabled()


def test_a_workspace_switch_while_advising_applies_when_it_ends(qtbot: QtBot) -> None:
    """Review fix: the advisor keeps a workspace switch made while advice runs and applies
    it when the advice ends."""
    release = threading.Event()

    class Slow(FakeSources):
        def __call__(self, environment_id: str, connected: bool) -> AdvisorSources | None:
            if connected:
                release.wait(5)
            return super().__call__(environment_id, connected)

    page, _messages = _make(qtbot, Slow())
    page.set_environment("env_uat", "Northwind / Sales / UAT")
    _find(page, QCheckBox, "advSnapshot").setChecked(False)
    _describe_two(page)
    _find(page, QPushButton, "advGo").click()
    assert page.busy
    page.show_workspace("ws_2", "cl_1")
    release.set()
    _wait_for_advice(qtbot, page)
    assert page.presenter._state.workspace_id == "ws_2"


def test_a_target_uses_the_snapshot_until_it_is_turned_off(qtbot: QtBot) -> None:
    sources = FakeSources()
    page, messages = _make(qtbot, sources)
    page.set_environment("env_uat", "Northwind / Sales / UAT")
    snapshot = _find(page, QCheckBox, "advSnapshot")
    assert snapshot.isEnabled()
    assert snapshot.isChecked()
    _describe_two(page)
    _find(page, QPushButton, "advGo").click()
    _wait_for_advice(qtbot, page)
    assert sources.calls == [("env_uat", False)]
    assert _find(page, QLabel, "advMode").text() == "Schema snapshot"
    assert "into Northwind / Sales / UAT" in _find(page, QLabel, "advHeading").text()
    snapshot.setChecked(False)
    assert page.presenter.view is None
    assert "Signs in" in _find(page, QPushButton, "advGo").toolTip()
    _find(page, QPushButton, "advGo").click()
    assert "Signing in to read describes and API limits…" in messages
    _wait_for_advice(qtbot, page)
    assert sources.calls[-1] == ("env_uat", True)
    assert _find(page, QLabel, "advMode").text() == "Connected"
    assert "(00Dsynthetic01)" in _find(page, QLabel, "advHeading").text()


def test_an_unbound_target_is_explained(qtbot: QtBot) -> None:
    page, messages = _make(qtbot, FakeSources(bound=False))
    page.set_environment("env_new", "New")
    _describe_two(page)
    _find(page, QPushButton, "advGo").click()
    qtbot.waitUntil(lambda: any("no saved sign-in" in m for m in messages), timeout=5000)
    assert page.presenter.view is None
    assert _find(page, QPushButton, "advGo").isEnabled()


def test_bad_rows_are_explained_without_running(qtbot: QtBot) -> None:
    page, messages = _make(qtbot)
    _type_row(page, 0, "Not an object!", 5)
    _find(page, QPushButton, "advGo").click()
    assert any("isn't an object API name" in m for m in messages)
    assert not page.busy


def test_count_from_a_table_marks_it_measured(qtbot: QtBot) -> None:
    page, _messages = _make(qtbot)
    _type_row(page, 0, "Contact", 3)
    rows = _find(page, QTableWidget, "advRows")
    count = _find(page, QPushButton, "advCount")
    assert not count.isEnabled()
    rows.selectRow(0)
    box = _find(page, QComboBox, "advTable")
    assert box.count() == 1
    box.setCurrentIndex(0)
    assert count.isEnabled()
    count.click()
    assert page.presenter.rows[0].records == 500
    spin = rows.cellWidget(0, 1)
    assert isinstance(spin, QSpinBox)
    assert spin.value() == 500
    assert _cells(rows, 3)[0] == "measured"
    measured = rows.item(0, 3)
    assert measured is not None
    assert measured.toolTip().startswith("Measured from")
    assert "measured from" in _find(page, QLabel, "advCounts").text()


def test_saved_mappings_and_operations_and_remove(qtbot: QtBot) -> None:
    page, messages = _make(qtbot)
    _find(page, QPushButton, "advMappings").click()
    assert messages[-1] == "Added 2 objects from saved mappings."
    rows = _find(page, QTableWidget, "advRows")
    assert _cells(rows, 0) == ["Account", "Contact"]
    operation = rows.cellWidget(1, 2)
    assert isinstance(operation, QComboBox)
    assert operation.currentData() == Operation.UPDATE.value
    operation.setCurrentIndex(operation.findData(Operation.UPSERT.value))
    operation.activated.emit(operation.currentIndex())
    assert page.presenter.rows[1].operation is Operation.UPSERT
    _find(page, QPushButton, "advMappings").click()
    assert messages[-1] == "No saved mapping adds an object that isn't listed."
    rows.selectRow(0)
    _find(page, QPushButton, "advRemove").click()
    assert _cells(rows, 0) == ["Contact"]


def test_exports_go_where_the_person_picks(qtbot: QtBot, tmp_path: Path) -> None:
    page, messages = _make(qtbot)
    _describe_two(page)
    _find(page, QPushButton, "advGo").click()
    _wait_for_advice(qtbot, page)
    target = tmp_path / "load-advice.json"
    page.pick_export_path = lambda kind: str(target)  # type: ignore[method-assign]
    _find(page, QPushButton, "advExportJson").click()
    assert json.loads(target.read_text(encoding="utf-8"))["mode"] == "offline"
    assert messages[-1] == "Saved the advice to load-advice.json."
    markdown = tmp_path / "load-advice.md"
    page.pick_export_path = lambda kind: str(markdown)  # type: ignore[method-assign]
    _find(page, QPushButton, "advExportMd").click()
    assert markdown.read_text(encoding="utf-8").startswith("# Load advice")
    page.pick_export_path = lambda kind: ""  # type: ignore[method-assign]
    before = len(messages)
    _find(page, QPushButton, "advExportMd").click()
    assert len(messages) == before


def test_an_edit_clears_the_advice(qtbot: QtBot) -> None:
    page, _messages = _make(qtbot)
    _describe_two(page)
    _find(page, QPushButton, "advGo").click()
    _wait_for_advice(qtbot, page)
    _type_row(page, 1, "Account", 250)
    assert page.presenter.view is None
    assert _find(page, QTableWidget, "advLines").rowCount() == 0


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def test_the_window_shows_the_advisor_page(qtbot: QtBot, setup: Setup, tmp_path: Path) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(setup.client.id)
    shell.open_workspace(setup.workspace.id)
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    win = MainWindow(shell, advisor=presenter)
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.waitExposed(win)
    win.go("advisor")
    stack = win.findChild(QStackedWidget, "pages")
    assert stack is not None
    page = win.findChild(AdvisorPage, "advisorPage")
    assert page is not None
    assert page.isVisible()
    assert page.presenter.table_choices()
    win.close()
