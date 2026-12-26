"""Render GUI-06's key screens in a process of their own (INT-049).

`tests/gui/test_screenshots.py` runs this file as a fresh Python process, so nothing an
earlier test did to the shared QApplication (fonts loaded, styles, glyph caches) can change
how text is drawn. Here the clock, the time zone and new record IDs are fixed, the bundled
Inter font is installed, and each screen is drawn in each skin at 1,280 by 800 over the
made-up data that `scripts/ui_screenshots.py` builds.

Usage: python tests/gui/render_key_screens.py OUT_DIR
"""

from __future__ import annotations

import importlib
import importlib.util
import itertools
import os
import pkgutil
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ui_screenshots.py"
SIZE = (1280, 800)
#: The fonts the app ships, the only fonts the screens may use.
BUNDLED_FONTS = ROOT / "src" / "dataloaderpp" / "ui" / "fonts"
SKINS = ("standard", "dark")
#: The fixed clock: a weekday afternoon, so "Today" and the dates drawn never change.
FROZEN = datetime(2026, 3, 2, 14, 30, tzinfo=UTC)


def fontconfig_file(folder: Path) -> Path:
    """Write a fontconfig file for the render process into `folder` and return its path.

    It holds the bundled fonts only, with no system folders or settings, and draws every
    glyph antialiased in grayscale with no hinting, so a machine's own fonts (an Inter
    installed on the system) or font settings (sub-pixel or hinted text) can't change the
    screens. The font cache stays in `folder`.
    """
    edits = "".join(
        f'<edit name="{name}" mode="assign">{value}</edit>'
        for name, value in (
            ("antialias", "<bool>true</bool>"),
            ("hinting", "<bool>false</bool>"),
            ("hintstyle", "<const>hintnone</const>"),
            ("rgba", "<const>none</const>"),
            ("lcdfilter", "<const>lcdnone</const>"),
            ("autohint", "<bool>false</bool>"),
            ("embeddedbitmap", "<bool>false</bool>"),
        )
    )
    path = folder / "fonts.conf"
    path.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        "<fontconfig>"
        f"<dir>{BUNDLED_FONTS}</dir>"
        f"<cachedir>{folder / 'cache'}</cachedir>"
        '<match target="pattern"><edit name="family" mode="append"><string>Inter</string>'
        "</edit></match>"
        f'<match target="font">{edits}</match>'
        "</fontconfig>\n",
        encoding="utf-8",
    )
    return path


#: Screen name -> (render function in the script, file stem it writes).
SCREENS: dict[str, tuple[str, str]] = {
    "home": ("render_home", "home"),
    "environments": ("render_environments", "environments"),
    "data_grid": ("render_explorer", "data"),
    "validate": ("render_validate", "validate"),
    "load_approval": ("render_plan_load", "plan_load-ready"),
    "quick_load": ("render_quick_load", "quick_load"),
    "where_rows_went": ("render_jobs", "jobs-where-rows-went"),
    "where_rows_reasons": ("render_jobs", "jobs-where-rows-reasons"),
}


class FrozenDatetime(datetime):
    """``datetime`` whose ``now`` is always ``FROZEN``."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> FrozenDatetime:
        moment = FROZEN if tz is None else FROZEN.astimezone(tz)
        return cls.fromtimestamp(moment.timestamp(), tz=moment.tzinfo if tz else None)


def shot_name(screen: str, skin: str) -> str:
    """The file the script writes for one screen in one skin."""
    return f"{SCREENS[screen][1]}-{skin}-{SIZE[0]}x{SIZE[1]}.png"


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ui_screenshots", SCRIPT)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fix_the_world() -> None:
    """Fix the time zone, the clock in every module of the package and new record IDs."""
    os.environ["TZ"] = "UTC"
    time.tzset()
    import dataloaderpp
    from dataloaderpp.core import models

    for _, name, _ in pkgutil.walk_packages(dataloaderpp.__path__, "dataloaderpp."):
        module = importlib.import_module(name)
        if getattr(module, "datetime", None) is datetime:
            module.datetime = FrozenDatetime  # type: ignore[attr-defined]
    counter = itertools.count(1)
    models.uuid = SimpleNamespace(uuid4=lambda: uuid.UUID(int=next(counter)))  # type: ignore[attr-defined]


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(args[0])
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    _fix_the_world()
    from PySide6.QtWidgets import QApplication

    from dataloaderpp.ui.design import typography

    app = QApplication(["dlpp-key-screens"])
    typography.install(app)
    script = _script()
    # One render function can write more than one key screen: call each once.
    for function in dict.fromkeys(function for function, _ in SCREENS.values()):
        render: Callable[..., Any] = getattr(script, function)
        render(out, SKINS, (SIZE,))
    missing = [
        shot_name(s, k) for s in SCREENS for k in SKINS if not (out / shot_name(s, k)).is_file()
    ]
    if missing:
        print(f"not written: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
