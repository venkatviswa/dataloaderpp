"""INT-065: the Advisor page in the Dec 15 visual standard, through real widgets: the title
row with Get advice as the one primary, the decision summary, the three recommendation
cards that open and close and show their rule IDs, the API table, what was not checked
inside Risks, the full table closed by default, the skin and the window wiring.
Synthetic only; no request is made."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QDockWidget,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.models import Operation
from dataloaderpp.core.preferences import Theme
from dataloaderpp.infrastructure.preferences import PreferencesStore
from dataloaderpp.ui.advisor_page import AdvisorPage
from dataloaderpp.ui.advisor_view import AdvisorPresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.unit.test_reconcile_service import Setup
from tests.unit.test_ui_advisor_view import FakeMappings, FakeSources, FakeTables

CARDS = ("order", "api", "risks")


def find[W: QObject](root: QWidget, kind: type[W], name: str) -> W:
    found = root.findChild(kind, name)
    assert found is not None, name
    return found


@pytest.fixture
def page(qtbot: QtBot) -> AdvisorPage:
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    made = AdvisorPage(presenter)
    qtbot.addWidget(made)
    made.show_workspace("ws_1", "cl_1")
    made.resize(1440, 900)
    made.show()
    qtbot.waitExposed(made)
    return made


def _describe(page: AdvisorPage) -> None:
    rows = find(page, QTableWidget, "advRows")
    plan = [
        ("Account", 12_000, Operation.UPSERT),
        ("Contact", 48_000, Operation.UPSERT),
        ("Opportunity", 900, Operation.INSERT),
    ]
    for index, (name, records, operation) in enumerate(plan):
        if index:
            find(page, QPushButton, "advAdd").click()
        item = rows.item(index, 0)
        assert item is not None
        item.setText(name)
        spin = rows.cellWidget(index, 1)
        assert isinstance(spin, QSpinBox)
        spin.setValue(records)
        page.presenter.set_operation(index, operation)


def _advise(qtbot: QtBot, page: AdvisorPage) -> None:
    _describe(page)
    find(page, QPushButton, "advGo").click()
    qtbot.waitUntil(lambda: page.presenter.view is not None and not page.busy, timeout=5000)


def test_the_title_row_holds_the_mark_and_the_one_primary(page: AdvisorPage) -> None:
    row = find(page, QWidget, "advTitleRow")
    mark = find(row, QLabel, "advMark")
    assert mark.property("pageMark") is True
    assert find(row, QLabel, "advTitle").text() == "Load Advisor"
    assert "nothing is written" in find(row, QLabel, "advWhat").text()
    go = find(row, QPushButton, "advGo")
    primaries = [b for b in page.findChildren(QPushButton) if b.property("primary")]
    assert primaries == [go]


def test_before_advice_the_empty_state_shows_and_the_cards_hide(page: AdvisorPage) -> None:
    assert find(page, QWidget, "advEmptyCard").isVisible()
    assert not find(page, QWidget, "advDecision").isVisible()
    for key in CARDS:
        assert not find(page, QWidget, f"advCard_{key}").isVisible()
    assert find(page, QScrollArea, "advAdviceScroll") is not None


def test_the_decision_summary_fills_after_advice(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    assert not find(page, QWidget, "advEmptyCard").isVisible()
    assert find(page, QWidget, "advDecision").isVisible()
    assert find(page, QLabel, "advDecOrder").text() == "Account → Contact → Opportunity"
    assert find(page, QLabel, "advDecOrderNote").text() == "Any order"
    api = find(page, QLabel, "advDecApi").text()
    assert "Opportunity: REST Collections" in api
    decision = page.presenter.view.decision if page.presenter.view else None
    assert decision is not None
    assert find(page, QLabel, "advDecCalls").text() == decision.calls_text
    blocking = find(page, QLabel, "advDecBlocking")
    assert blocking.text() == "None"
    assert blocking.property("chip") == "success"
    assert find(page, QLabel, "advDecWarnings").text() == "None"


def test_the_cards_open_close_and_show_rule_ids(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    view = page.presenter.view
    assert view is not None
    for card in view.cards:
        box = find(page, QWidget, f"advCard_{card.key}")
        assert box.isVisible()
        toggle = find(box, QPushButton, f"advCardToggle_{card.key}")
        assert toggle.text() == f"{card.number}  {card.title}"
        assert find(box, QLabel, f"advCardChip_{card.key}").text() == card.chip
        body = find(box, QWidget, f"advCardBody_{card.key}")
        assert body.isVisible()
        toggle.click()
        assert not body.isVisible()
        toggle.click()
        assert body.isVisible()
    order = find(page, QWidget, "advCard_order")
    rules = [label for label in order.findChildren(QLabel) if label.property("ruleIds")]
    assert rules
    assert not any(label.isVisible() for label in rules)
    show = find(order, QPushButton, "advCardRules_order")
    assert show.text() == "Show rule IDs"
    show.click()
    assert all(label.isVisible() for label in rules)
    assert any("ADV-02" in label.text() for label in rules)
    assert show.text() == "Hide rule IDs"


def test_the_api_card_has_one_row_per_object(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    table = find(page, QTableWidget, "advApiTable")
    assert table.rowCount() == 3
    headers = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]  # type: ignore[union-attr]
    assert headers == ["#", "Object", "Operation", "Records", "API", "Jobs", "Batches", "Requests"]
    cells = [table.item(2, c).text() for c in range(table.columnCount())]  # type: ignore[union-attr]
    assert cells[:5] == ["3", "Opportunity", "Insert", "900", "REST Collections"]


def test_not_checked_sits_inside_risks(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    risks = find(page, QWidget, "advCard_risks")
    text = find(risks, QLabel, "advNotCheckedText")
    assert text.text().startswith("? ")
    assert find(risks, QLabel, "advCardChip_risks").text() == "Clear"


def test_the_full_table_is_closed_by_default(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    lines = find(page, QTableWidget, "advLines")
    assert lines.rowCount() > 0
    assert not lines.isVisible()
    toggle = find(page, QPushButton, "advCardToggle_lines")
    assert toggle.text() == "All lines with rule IDs"
    toggle.click()
    assert lines.isVisible()


def test_an_edit_hides_the_cards_again(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    spin = find(page, QTableWidget, "advRows").cellWidget(0, 1)
    assert isinstance(spin, QSpinBox)
    spin.setValue(12_001)
    assert page.presenter.view is None
    assert find(page, QWidget, "advEmptyCard").isVisible()
    assert not find(page, QWidget, "advCard_api").isVisible()


def test_the_page_repaints_in_a_new_skin(qtbot: QtBot, page: AdvisorPage) -> None:
    _advise(qtbot, page)
    page.set_skin(SKINS[SkinId.DARK])
    assert page.skin().id is SkinId.DARK
    icon = find(page, QLabel, "advDecIcon_order")
    pixmap = icon.pixmap()
    assert not pixmap.isNull()


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    made = Setup(tmp_path)
    yield made
    made.close()


def test_the_window_gives_the_page_its_skin_and_the_context_steps_aside(
    qtbot: QtBot, setup: Setup, tmp_path: Path
) -> None:
    store = PreferencesStore(tmp_path / "prefs" / "preferences.toml")
    shell = ShellPresenter(
        setup.registry, setup.workspaces, store, loaded=store.load().preferences, environ={}
    )
    shell.select_client(setup.client.id)
    shell.open_workspace(setup.workspace.id)
    shell.set_theme(Theme.DARK)
    presenter = AdvisorPresenter(FakeTables(), FakeMappings(), FakeSources())
    window = MainWindow(shell, advisor=presenter)
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    window.go("advisor")
    assert not context.isVisible()
    page = window.findChild(AdvisorPage)
    assert page is not None
    assert page.skin().id is SkinId.DARK
    window.close()
