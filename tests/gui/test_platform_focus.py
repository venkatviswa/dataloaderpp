"""INT-067: Tab reaches every control on macOS too.

macOS asks Qt to tab only between text fields, and Qt gives a drop-down there Tab focus
alone, so Tab skipped every drop-down on the Mac runner (NFR accessibility, GUI-05).
These tests set up those two macOS defaults on any platform."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import theme
from dataloaderpp.ui.skins import SKINS, SkinId
from tests.gui.harness.accessibility import unreachable_by_tab

TEXT_ONLY = Qt.TabFocusBehavior.TabFocusTextControls


@pytest.fixture
def mac_tabbing() -> Iterator[None]:
    hints = QGuiApplication.styleHints()
    before = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(TEXT_ONLY)
    yield
    hints.setTabFocusBehavior(before)


def test_the_app_tabs_to_every_control(qtbot: QtBot, mac_tabbing: None) -> None:
    theme.use_fusion()
    behavior = QGuiApplication.styleHints().tabFocusBehavior()
    assert behavior == Qt.TabFocusBehavior.TabFocusAllControls


def test_a_drop_down_with_tab_focus_only_is_reachable(qtbot: QtBot, mac_tabbing: None) -> None:
    page = QWidget()
    qtbot.addWidget(page)
    layout = QVBoxLayout(page)
    text = QLineEdit(page)
    text.setObjectName("first")
    combo = QComboBox(page)
    combo.setObjectName("picker")
    combo.addItems(["a", "b"])
    combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # what Qt gives a drop-down on macOS
    layout.addWidget(text)
    layout.addWidget(combo)
    theme.apply_to(page, SKINS[SkinId.STANDARD])
    QGuiApplication.styleHints().setTabFocusBehavior(TEXT_ONLY)  # the macOS default again
    page.show()
    qtbot.waitExposed(page)
    policy = combo.focusPolicy()
    assert policy & Qt.FocusPolicy.StrongFocus == Qt.FocusPolicy.StrongFocus
    assert unreachable_by_tab(page) == []
