"""INT-049, GUI-06: the key screens in the light and dark skins, compared with reviewed
baselines on Linux offscreen, the single reference platform.

Home, the Environment Manager, the data grid, Validate, the load approval (Plan this load
with the code typed), the Quick Load approval step and the Load page's Where rows went tab
on its Waterfall and on Reasons (INT-150), each at 1,280 by 800 with the
bundled Inter font, over the made-up data that `scripts/ui_screenshots.py` builds. They are
drawn once per test run by `render_key_screens.py` in a fresh process, with the clock, the
time zone and new record IDs fixed, so earlier tests can't change how text is drawn and the
times and IDs on screen are the same on every run. Baselines are written only with
DLPP_UPDATE_BASELINES=1 outside CI and change only in a reviewed pull request.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from tests.gui.harness.screenshots import assert_matches_baseline
from tests.gui.render_key_screens import (
    BUNDLED_FONTS,
    FROZEN,
    ROOT,
    SCREENS,
    SIZE,
    SKINS,
    FrozenDatetime,
    fontconfig_file,
    shot_name,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="screenshots compare on Linux offscreen only (GUI-06)"
)

RENDER = Path(__file__).resolve().parent / "render_key_screens.py"
RENDER_TIMEOUT = 300


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Every key screen in every skin, drawn in a fresh process."""
    out = tmp_path_factory.mktemp("key-screens")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["DLPP_DATA_DIR"] = str(tmp_path_factory.mktemp("key-screens-data"))
    env["FONTCONFIG_FILE"] = str(fontconfig_file(tmp_path_factory.mktemp("key-screens-fonts")))
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), env.get("PYTHONPATH")]))
    done = subprocess.run(  # noqa: S603 - our own script with the running interpreter
        [sys.executable, str(RENDER), str(out)],
        capture_output=True,
        text=True,
        timeout=RENDER_TIMEOUT,
        env=env,
        cwd=ROOT,
        check=False,
    )
    assert done.returncode == 0, f"rendering failed:\n{done.stderr[-4000:]}"
    return out


@pytest.mark.parametrize("skin", SKINS)
@pytest.mark.parametrize("screen", list(SCREENS))
def test_screen_matches_its_baseline(
    screen: str, skin: str, shots: Path, tmp_path: Path, qapp: QApplication
) -> None:
    del qapp  # the comparison reads pixels through Qt, which needs the app
    image = QImage(str(shots / shot_name(screen, skin)))
    assert (image.width(), image.height()) == SIZE
    assert_matches_baseline(image, f"screen-{screen}-{skin}", tmp_path / "diffs")


def test_the_frozen_clock_is_fixed() -> None:
    assert FrozenDatetime.now(UTC) == FROZEN
    assert FrozenDatetime.now(UTC).isoformat() == "2026-03-02T14:30:00+00:00"


def test_the_screens_are_drawn_with_the_bundled_fonts_and_fixed_font_settings(
    tmp_path: Path,
) -> None:
    # A machine's own fonts and font settings (an Inter installed on the system, sub-pixel
    # or hinted text) changed about 5% of every screen between two Linux machines, so the
    # screens see only the bundled fonts, drawn the same way everywhere.
    text = fontconfig_file(tmp_path).read_text(encoding="utf-8")
    assert f"<dir>{BUNDLED_FONTS}</dir>" in text
    assert text.count("<dir>") == 1
    assert "<include" not in text
    for setting, value in (
        ("antialias", "<bool>true</bool>"),
        ("hinting", "<bool>false</bool>"),
        ("hintstyle", "<const>hintnone</const>"),
        ("rgba", "<const>none</const>"),
        ("lcdfilter", "<const>lcdnone</const>"),
        ("autohint", "<bool>false</bool>"),
    ):
        assert f'<edit name="{setting}" mode="assign">{value}</edit>' in text
    assert str(tmp_path) in text  # the font cache stays in the run's own folder
