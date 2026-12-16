"""INT-054: the bundled Lucide icons and how they are recolored per skin and state."""

from __future__ import annotations

import re
from importlib.resources import files

import pytest
from PySide6.QtGui import QIcon
from pytestqt.qtbot import QtBot

from dataloaderpp.ui import icons
from dataloaderpp.ui.shell import NAV_PAGES

FOLDER = files("dataloaderpp.ui") / "icons"
UNSAFE = re.compile(r"<script|<foreignObject|href=|on[a-z]+=", re.IGNORECASE)


def test_every_named_icon_is_a_plain_svg_in_the_package() -> None:
    assert icons.NAMES
    for name in icons.NAMES:
        text = (FOLDER / f"{name}.svg").read_text(encoding="utf-8")
        assert text.lstrip().startswith("<!-- @license lucide-static"), name
        assert 'stroke="currentColor"' in text, name
        assert not UNSAFE.search(text), name


def test_every_svg_in_the_folder_is_named() -> None:
    found = {
        entry.name.removesuffix(".svg") for entry in FOLDER.iterdir() if entry.name.endswith(".svg")
    }
    assert found == icons.NAMES


def test_lucide_license_ships_beside_the_icons() -> None:
    license_text = (FOLDER / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("ISC License")
    assert "Feather" in license_text


def test_every_rail_page_has_an_icon() -> None:
    # Privacy keeps its icon for 0.5.0, though the rail hides it until then (INT-080).
    assert {key for key, _ in NAV_PAGES} | {"privacy"} == set(icons.RAIL)
    assert set(icons.RAIL.values()) <= icons.NAMES


def test_svg_is_recolored() -> None:
    data = icons.svg_bytes("house", "#2457d6")
    assert b"#2457d6" in data
    assert b"currentColor" not in data


def test_an_unknown_icon_is_refused() -> None:
    with pytest.raises(KeyError, match="no-such-icon"):
        icons.svg_bytes("no-such-icon", "#000000")


def test_icon_has_a_pixmap_per_state(qtbot: QtBot) -> None:
    del qtbot  # a QApplication must exist for pixmaps
    made = icons.icon("house", "#1b1f24", checked="#2457d6", disabled="#8a919c")
    assert not made.isNull()
    normal = made.pixmap(20, 20, QIcon.Mode.Normal, QIcon.State.Off).toImage()
    on = made.pixmap(20, 20, QIcon.Mode.Normal, QIcon.State.On).toImage()
    off = made.pixmap(20, 20, QIcon.Mode.Disabled, QIcon.State.Off).toImage()
    assert normal != on
    assert normal != off
