"""INT-048, GUI-05: every interactive widget has a name, and Tab reaches every action."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from pytestqt.qtbot import QtBot

from tests.gui.harness.accessibility import tab_stops, unnamed_widgets, unreachable_by_tab
from tests.gui.samples import SampleTableModel


def _show(qtbot: QtBot, widget: QWidget) -> QWidget:
    qtbot.addWidget(widget)
    widget.show()
    qtbot.waitExposed(widget)
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)
    return widget


def _form() -> tuple[QWidget, list[QWidget]]:
    window = QWidget()
    form = QFormLayout(window)
    name = QLineEdit(objectName="name")
    kind = QComboBox(objectName="kind")
    kind.setEditable(True)
    kind.addItems(["Sandbox", "Production"])
    batch = QSpinBox(objectName="batch")
    save = QPushButton("Save", objectName="save")
    form.addRow("Name", name)
    form.addRow("Kind", kind)
    form.addRow("Batch size", batch)
    form.addRow(save)
    return window, [name, kind, batch, save]


def test_a_named_form_passes(qtbot: QtBot) -> None:
    window, _ = _form()
    _show(qtbot, window)
    assert unnamed_widgets(window) == []


def test_an_unnamed_edit_and_an_icon_only_button_are_found(qtbot: QtBot) -> None:
    window = QWidget()
    layout = QVBoxLayout(window)
    layout.addWidget(QLineEdit(objectName="filter"))
    layout.addWidget(QToolButton(objectName="refresh"))
    named = QToolButton(objectName="clear")
    named.setAccessibleName("Clear filter")
    layout.addWidget(named)
    _show(qtbot, window)
    assert unnamed_widgets(window) == ["QLineEdit 'filter'", "QToolButton 'refresh'"]


def test_an_unnamed_widget_without_an_object_name_is_still_described(qtbot: QtBot) -> None:
    window = QWidget()
    QVBoxLayout(window).addWidget(QLineEdit())
    _show(qtbot, window)
    assert unnamed_widgets(window) == ["QLineEdit (no object name)"]


def test_hidden_widgets_are_not_checked(qtbot: QtBot) -> None:
    window = QWidget()
    hidden = QLineEdit(objectName="hidden")
    QVBoxLayout(window).addWidget(hidden)
    _show(qtbot, window)
    hidden.hide()
    assert unnamed_widgets(window) == []


def test_parts_inside_a_combo_box_and_scroll_bars_are_ignored(qtbot: QtBot) -> None:
    window = QWidget()
    layout = QVBoxLayout(window)
    view = QTableView(objectName="grid")
    view.setAccessibleName("Rows")
    view.setModel(SampleTableModel([(f"Object {i}", i) for i in range(200)]))
    combo = QComboBox(objectName="pick")
    combo.setEditable(True)
    combo.setAccessibleName("Object")
    layout.addWidget(view)
    layout.addWidget(combo)
    window.resize(300, 200)
    _show(qtbot, window)
    assert unnamed_widgets(window) == []


def test_tab_visits_the_form_in_order(qtbot: QtBot) -> None:
    window, widgets = _form()
    _show(qtbot, window)
    assert tab_stops(window) == widgets
    assert unreachable_by_tab(window) == []


def test_a_button_without_keyboard_focus_is_unreachable(qtbot: QtBot) -> None:
    window, _ = _form()
    help_button = QPushButton("Help", objectName="help")
    help_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    window.layout().addWidget(help_button)
    _show(qtbot, window)
    assert unreachable_by_tab(window) == ["QPushButton 'help'"]


def test_widgets_after_a_tab_trap_are_unreachable(qtbot: QtBot) -> None:
    window = QWidget()
    layout = QVBoxLayout(window)
    first = QLineEdit(objectName="first")
    first.setAccessibleName("First")
    trap = QTableView(objectName="trap")
    trap.setModel(SampleTableModel([("Account", 1), ("Contact", 2)]))
    after = QPushButton("After", objectName="after")
    for widget in (first, trap, after):
        layout.addWidget(widget)
    _show(qtbot, window)
    assert "QPushButton 'after'" in unreachable_by_tab(window)


def test_disabled_widgets_need_not_be_reached(qtbot: QtBot) -> None:
    window, widgets = _form()
    widgets[3].setEnabled(False)
    _show(qtbot, window)
    assert unreachable_by_tab(window) == []
