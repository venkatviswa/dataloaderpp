"""INT-048, GUI-06 tooling: screenshots compared with a tolerance against reviewed baselines.

Screenshot tests run on Linux offscreen only, the single reference platform.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from tests.gui.harness import screenshots
from tests.gui.harness.screenshots import assert_matches_baseline, compare, render

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="screenshots compare on Linux offscreen only (GUI-06)"
)


class Swatch(QWidget):
    """Flat colour blocks with no text or anti-aliasing, so the pixels are exact."""

    def __init__(self, shift: int = 0) -> None:
        super().__init__()
        self.shift = shift

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#f4f4f4"))
        painter.fillRect(QRect(10 + self.shift, 10, 60, 40), QColor("#1f6feb"))
        painter.fillRect(QRect(90, 10, 60, 40), QColor("#d1242f"))
        painter.end()


@pytest.fixture(autouse=True)
def _offscreen_only() -> None:
    if QGuiApplication.platformName() != "offscreen":
        pytest.skip("screenshots compare on the offscreen platform only (GUI-06)")


def _image(qtbot: QtBot, shift: int = 0) -> QImage:
    widget = Swatch(shift)
    qtbot.addWidget(widget)
    return render(widget, 160, 60)


def test_render_has_the_requested_size(qtbot: QtBot) -> None:
    image = _image(qtbot)
    assert (image.width(), image.height()) == (160, 60)


def test_the_same_image_matches(qtbot: QtBot) -> None:
    diff = compare(_image(qtbot), _image(qtbot))
    assert diff.size_matches
    assert diff.mismatched == 0
    assert diff.total == 160 * 60


def test_small_colour_jitter_is_within_tolerance(qtbot: QtBot) -> None:
    actual = _image(qtbot)
    jittered = actual.copy()
    pixel = jittered.pixelColor(5, 5)
    jittered.setPixelColor(5, 5, QColor(pixel.red() - 3, pixel.green(), pixel.blue()))
    assert compare(actual, jittered).mismatched == 0
    assert compare(actual, jittered, channel_tolerance=2).mismatched == 1


def test_a_moved_shape_fails_and_writes_the_images(qtbot: QtBot, tmp_path: Path) -> None:
    baselines = tmp_path / "baselines"
    baselines.mkdir()
    assert _image(qtbot).save(str(baselines / "swatch.png"))
    out = tmp_path / "out"
    with pytest.raises(AssertionError, match=r"swatch differs from its baseline: \d+ of 9600"):
        assert_matches_baseline(_image(qtbot, shift=5), "swatch", out, baselines=baselines)
    assert (out / "swatch.actual.png").is_file()
    assert (out / "swatch.diff.png").is_file()


def test_a_size_change_fails(qtbot: QtBot) -> None:
    widget = Swatch()
    qtbot.addWidget(widget)
    diff = compare(render(widget, 160, 60), render(widget, 161, 60))
    assert not diff.size_matches


def test_a_size_change_against_a_baseline_says_so(qtbot: QtBot, tmp_path: Path) -> None:
    widget = Swatch()
    qtbot.addWidget(widget)
    assert render(widget, 161, 60).save(str(tmp_path / "swatch.png"))
    with pytest.raises(AssertionError, match="size"):
        assert_matches_baseline(
            render(widget, 160, 60), "swatch", tmp_path / "o", baselines=tmp_path
        )


def test_a_missing_baseline_fails_with_how_to_write_one(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(screenshots.UPDATE_ENV, raising=False)
    with pytest.raises(AssertionError, match=f"{screenshots.UPDATE_ENV}=1"):
        assert_matches_baseline(_image(qtbot), "new", tmp_path / "out", baselines=tmp_path)
    assert not (tmp_path / "new.png").exists()


def test_update_mode_writes_the_baseline_and_skips(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CI", raising=False)  # CI never writes baselines; this test runs as local
    monkeypatch.setenv(screenshots.UPDATE_ENV, "1")
    with pytest.raises(pytest.skip.Exception, match="review it in a pull request"):
        assert_matches_baseline(_image(qtbot), "new", tmp_path / "out", baselines=tmp_path)
    written = QImage(str(tmp_path / "new.png"))
    assert compare(_image(qtbot), written).mismatched == 0


def test_the_committed_swatch_baseline_matches(qtbot: QtBot, tmp_path: Path) -> None:
    assert_matches_baseline(_image(qtbot), "harness-swatch", tmp_path)


def test_baselines_are_never_written_in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv(screenshots.UPDATE_ENV, "1")
    assert not screenshots.update_requested()
    monkeypatch.delenv("CI")
    assert screenshots.update_requested()


def test_painter_colours_are_exact(qtbot: QtBot) -> None:
    image = _image(qtbot)
    assert image.pixelColor(20, 20).name() == "#1f6feb"
    assert image.pixelColor(100, 20).name() == "#d1242f"
    assert image.pixelColor(0, 0).name() == "#f4f4f4"
