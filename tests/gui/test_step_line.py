"""INT-113: the step line under the strip, on every step page and nowhere else."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from dataloaderpp.ui.home_view import Step, step_line
from dataloaderpp.ui.shell import MainWindow
from tests.gui.test_import_after_import import (  # noqa: F401 - fixtures
    imported,
    shell,
    window,
)


def _line(window: MainWindow) -> QLabel:  # noqa: F811
    label = window.findChild(QLabel, "stepPurpose")
    assert label is not None
    return label


def test_the_line_follows_the_step_on_screen(window: MainWindow, imported: str) -> None:  # noqa: F811
    assert window.current_page() == "profile"
    assert _line(window).isVisible() is True
    assert _line(window).text() == step_line(Step.PROFILE)
    window.go("data")
    assert _line(window).text() == step_line(Step.IMPORT)
    window.go("prepare")
    assert _line(window).text() == step_line(Step.PREPARE)
    window.go("map")
    assert _line(window).text() == step_line(Step.MAP)


def test_home_has_no_step_line(window: MainWindow, imported: str) -> None:  # noqa: F811
    window.go("home")
    assert _line(window).isVisible() is False
