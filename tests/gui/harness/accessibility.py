"""Accessibility checks for GUI tests (GUI-05): names and Tab order.

A widget's name is what Qt reports to screen readers (``QAccessible`` Name), so button
text and a form label count. Parts inside a compound widget (the edit inside a combo box
or spin box, an item view's scroll bars and headers) are checked as part of that widget.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QScrollBar,
    QTabBar,
    QTextEdit,
    QWidget,
)

INTERACTIVE = (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QTabBar,
    QTextEdit,
)
MAX_TAB_PRESSES = 200


def describe(widget: QWidget) -> str:
    """Class and object name, for failure messages; never the widget's text."""
    name = widget.objectName()
    return (
        f"{type(widget).__name__} '{name}'" if name else f"{type(widget).__name__} (no object name)"
    )


def _inside_another(widget: QWidget, root: QWidget) -> bool:
    parent = widget.parentWidget()
    while parent is not None and parent is not root:
        if isinstance(parent, INTERACTIVE):
            return True
        parent = parent.parentWidget()
    return False


def interactive_widgets(root: QWidget) -> list[QWidget]:
    """Visible interactive widgets under ``root`` (and ``root`` itself), in tree order."""
    found: list[QWidget] = []
    for widget in [root, *root.findChildren(QWidget)]:
        if not isinstance(widget, INTERACTIVE) or isinstance(widget, QScrollBar):
            continue
        visible = widget.isVisible() if widget is root else widget.isVisibleTo(root)
        if visible and not _inside_another(widget, root):
            found.append(widget)
    return found


def accessible_name(widget: QWidget) -> str:
    interface = QAccessible.queryAccessibleInterface(widget)
    return "" if interface is None else interface.text(QAccessible.Text.Name).strip()


def unnamed_widgets(root: QWidget) -> list[str]:
    """Visible interactive widgets that a screen reader would announce without a name."""
    return [describe(w) for w in interactive_widgets(root) if not accessible_name(w)]


def _focus_owner(widget: QWidget, root: QWidget) -> QWidget:
    """The checked widget that owns ``widget``: itself, or the compound widget around it."""
    owner = widget
    parent = widget.parentWidget()
    while parent is not None and parent is not root:
        if isinstance(parent, INTERACTIVE):
            owner = parent
        parent = parent.parentWidget()
    return owner


def tab_stops(window: QWidget) -> list[QWidget]:
    """Press Tab from the first focusable widget and record each stop until focus comes back
    round (or ``MAX_TAB_PRESSES`` is reached, as when a widget traps Tab).

    ``window`` must be shown and active.
    """
    candidates = [
        w
        for w in interactive_widgets(window)
        if w.isEnabled() and w.focusPolicy() & Qt.FocusPolicy.TabFocus
    ]
    if not candidates:
        return []
    candidates[0].setFocus(Qt.FocusReason.TabFocusReason)
    QApplication.processEvents()
    stops: list[QWidget] = []
    for _ in range(MAX_TAB_PRESSES):
        focused = QApplication.focusWidget()
        if focused is None:
            break
        owner = _focus_owner(focused, window)
        if stops and owner is stops[0]:
            break
        if not stops or owner is not stops[-1]:
            stops.append(owner)
        QTest.keyClick(focused, Qt.Key.Key_Tab)
    return stops


def unreachable_by_tab(window: QWidget) -> list[str]:
    """Visible, enabled interactive widgets that Tab never reaches."""
    reached = {id(w) for w in tab_stops(window)}
    return [
        describe(w) for w in interactive_widgets(window) if w.isEnabled() and id(w) not in reached
    ]
