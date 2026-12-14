"""Applies a skin from `ui.skins` to Qt (INT-012): a palette and one stylesheet, set on the
window rather than the whole application, and what the desktop asks for (dark, more
contrast)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QWidget

from dataloaderpp.ui.skins import Skin, stylesheet


def desktop_preferences() -> tuple[bool, bool]:
    """``(dark, high_contrast)`` as the desktop reports them; both False when unknown."""
    hints = QGuiApplication.styleHints()
    dark = hints.colorScheme() == Qt.ColorScheme.Dark
    high_contrast = hints.accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast
    return dark, high_contrast


def palette(skin: Skin) -> QPalette:
    t = skin.tokens
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.window,
        QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.panel,
        QPalette.ColorRole.AlternateBase: t.window,
        QPalette.ColorRole.Text: t.text,
        QPalette.ColorRole.Button: t.panel,
        QPalette.ColorRole.ButtonText: t.text,
        QPalette.ColorRole.Highlight: t.accent,
        QPalette.ColorRole.HighlightedText: t.accent_text,
        QPalette.ColorRole.Link: t.accent,
        QPalette.ColorRole.PlaceholderText: t.muted,
        QPalette.ColorRole.ToolTipBase: t.panel,
        QPalette.ColorRole.ToolTipText: t.text,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.disabled))
    return pal


def apply_to(widget: QWidget, skin: Skin) -> None:
    widget.setPalette(palette(skin))
    widget.setStyleSheet(stylesheet(skin))
