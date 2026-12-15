"""INT-060: the SOQL workbench in the Dec 15 visual standard, driven through real widgets
over the real workbench, a scripted reader and fixture schema. Nothing reaches a real org."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QTextCharFormat
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QLabel,
    QPushButton,
    QSplitter,
    QTableView,
    QWidget,
)
from pytestqt.qtbot import QtBot

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.prepare_view import PreparePresenter
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.query_page import QueryPage
from dataloaderpp.ui.query_view import QueryPresenter
from dataloaderpp.ui.query_widgets import SoqlEditor
from dataloaderpp.ui.shell import MainWindow
from dataloaderpp.ui.skins import SKINS, SkinId, soql_colors, warning_card_color
from dataloaderpp.ui.soql_syntax import TokenKind
from tests.gui.harness.services import FakeServices
from tests.gui.test_query_page import SOQL, Opened, _run, _settle, find, opened, workspace

__all__ = ["opened", "workspace"]


@pytest.fixture
def page(qtbot: QtBot, opened: Opened, workspace: tuple[str, str]) -> Iterator[QueryPage]:
    made = QueryPage(QueryPresenter(opened))
    qtbot.addWidget(made)
    made.resize(1280, 760)
    made.show()
    qtbot.waitExposed(made)
    made.show_workspace(*workspace)
    made.set_environment("env_prod", "Northwind / Sales / PROD", production=True)
    _settle(qtbot, made)
    yield made
    made.shutdown()


def _editor(page: QueryPage) -> SoqlEditor:
    found = page.findChild(SoqlEditor, "soqlEditor")
    assert found is not None
    return found


def test_the_title_row(page: QueryPage) -> None:
    row = find(page, QWidget, "queryTitleRow")
    mark = find(row, QLabel, "queryMark")
    assert mark.property("pageMark") is True
    assert mark.property("iconName") == "database"
    assert find(row, QLabel, "queryTitle").text() == "SOQL workbench"
    assert find(row, QLabel, "queryTitle").property("role") == "pageTitle"
    assert find(row, QLabel, "queryEnvironment").text() == "Northwind / Sales / PROD"
    find(row, QWidget, "historyBox")
    chips = [find(row, QLabel, name).text() for name in ("safetyChip0", "safetyChip1")]
    assert chips == ["Production", "Read-only"]


def test_production_sits_on_a_warning_card(page: QueryPage) -> None:
    card = find(page, QFrame, "safetyBanner")
    assert card.property("tone") == "warning"
    assert find(page, QLabel, "queryBanner").text().startswith("Production · read-only")
    icon = find(card, QLabel, "safetyIcon")
    assert icon.property("iconName") == "shield"


def test_a_sandbox_sits_on_a_quiet_card(qtbot: QtBot, page: QueryPage) -> None:
    page.set_environment("env_dev", "Northwind / Sales / DEV", production=False)
    _settle(qtbot, page)
    assert find(page, QFrame, "safetyBanner").property("tone") == "info"
    assert find(page, QLabel, "safetyChip0").text() == "Not production"


def test_panes_and_the_splitter(page: QueryPage) -> None:
    assert find(page, QFrame, "objectExplorer").property("pane") == "left"
    assert find(page, QFrame, "queryInspector").property("pane") == "right"
    split = find(page, QSplitter, "queryWorkSplitter")
    assert split.orientation() == Qt.Orientation.Vertical
    assert split.widget(0).objectName() == "queryEditor"
    assert split.widget(1).objectName() == "queryResults"
    assert _editor(page).maximumHeight() > 1000
    primaries = [b for b in page.findChildren(QPushButton) if b.property("primary") is True]
    assert [b.objectName() for b in primaries if b.isVisible()] == ["runButton"]


def test_the_editor_has_line_numbers_and_monospace(page: QueryPage) -> None:
    editor = _editor(page)
    editor.setPlainText("SELECT Id\nFROM Account\nLIMIT 5")
    assert editor.blockCount() == 3
    assert editor.gutter_width() > 0
    assert editor.viewportMargins().left() == editor.gutter_width()
    assert editor.font().styleHint() == editor.font().StyleHint.Monospace or (
        editor.font().fixedPitch()
    )


def _color_at(editor: SoqlEditor, line: int, column: int) -> str:
    """The highlighter's color at ``column`` of ``line``, or "" for plain text."""
    block = editor.document().findBlockByNumber(line)
    ranges = block.layout().formats()
    for item in ranges:
        if item.start <= column < item.start + item.length:
            return QTextCharFormat(item.format).foreground().color().name()
    return ""


def test_keywords_and_strings_are_colored_in_the_skin(page: QueryPage) -> None:
    editor = _editor(page)
    editor.setPlainText("SELECT Id FROM Account WHERE Name = 'Acme' LIMIT 5")
    colors = soql_colors(SKINS[SkinId.STANDARD])
    assert _color_at(editor, 0, 0) == colors[TokenKind.KEYWORD]
    assert _color_at(editor, 0, 37) == colors[TokenKind.STRING]
    assert _color_at(editor, 0, 49) == colors[TokenKind.NUMBER]
    page.set_skin(SKINS[SkinId.DARK])
    dark = soql_colors(SKINS[SkinId.DARK])
    assert _color_at(editor, 0, 0) == dark[TokenKind.KEYWORD]


def test_completion_offers_objects_and_read_fields(qtbot: QtBot, page: QueryPage) -> None:
    editor = _editor(page)
    editor.setFocus()
    editor.setPlainText("SELECT Id FROM Acc")
    editor.moveCursor(editor.textCursor().MoveOperation.End)
    editor.complete_now()
    popup = editor.completer().popup()
    assert popup.isVisible()
    assert editor.completer().currentCompletion() == "Account"
    editor.insert_completion("Account")
    assert editor.toPlainText() == "SELECT Id FROM Account"
    popup.hide()


def test_typing_two_letters_opens_completion(qtbot: QtBot, page: QueryPage) -> None:
    editor = _editor(page)
    editor.setFocus()
    qtbot.keyClicks(editor, "SELECT Id FROM Ca")
    assert editor.completer().popup().isVisible()
    assert editor.completer().currentCompletion() == "Case"
    qtbot.keyClick(editor.completer().popup(), Qt.Key.Key_Escape)


def test_the_inspector_shows_the_run_and_export(qtbot: QtBot, page: QueryPage) -> None:
    inspector = find(page, QFrame, "queryInspector")
    assert find(inspector, QLabel, "factsEmpty").isVisible()
    _run(qtbot, page)
    values = {
        find(inspector, QLabel, f"factLabel{i}").text(): find(
            inspector, QLabel, f"factValue{i}"
        ).text()
        for i in range(5)
    }
    assert values["Rows read"] == "250"
    assert values["Object"] == "Account"
    assert not find(inspector, QLabel, "factsEmpty").isVisible()
    panel = find(inspector, QFrame, "exportPanel")
    assert not panel.isVisible()
    find(page, QPushButton, "exportButton").click()
    assert panel.isVisible()


def test_copy_puts_the_selected_rows_on_the_clipboard(qtbot: QtBot, page: QueryPage) -> None:
    _run(qtbot, page, SOQL)
    grid = find(page, QTableView, "resultsGrid")
    grid.selectRow(0)
    find(page, QPushButton, "copyButton").click()
    lines = QGuiApplication.clipboard().text().splitlines()
    assert lines[0] == "Id\tName\tBillingState"
    assert lines[1].startswith("001SYNTH00")
    assert len(lines) == 2
    QGuiApplication.clipboard().clear()
    grid.setFocus()
    qtbot.keyClick(grid, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QGuiApplication.clipboard().text().splitlines()[0] == "Id\tName\tBillingState"


def test_the_warning_card_uses_the_skins_tint() -> None:
    assert warning_card_color(SKINS[SkinId.STANDARD])


def test_the_context_pane_steps_aside_on_query_and_prepare(
    qtbot: QtBot, fake_services: FakeServices, opened: Opened
) -> None:
    shell = ShellPresenter(
        fake_services.registry,
        fake_services.workspaces,
        fake_services.preferences,
        loaded=fake_services.preferences.load().preferences,
        environ={},
    )
    shell.set_theme(Theme.STANDARD)
    window = MainWindow(
        shell,
        query=QueryPresenter(opened),
        prepare=PreparePresenter(fake_services.previews, fake_services.recipes),
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    context = window.findChild(QDockWidget, "contextPane")
    assert context is not None
    assert context.isVisible()
    window.go("query")
    assert not context.isVisible()
    window.go("prepare")
    assert not context.isVisible()
    window.go("home")
    assert context.isVisible()
    window.close()
    shell.shutdown()
