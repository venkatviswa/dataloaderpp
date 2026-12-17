"""INT-114: Map's line with no org says the same as its Connect card.

Venkat, Dec 17, on Map with no org: it said "Pick a target environment in the left panel to
read its fields", but there is no left panel since the Environment Manager became a page
(INT-058). The Connect card under it says to connect an org in the Environment Manager.
The card's own title is checked in tests/gui/test_map_subtitle_card.py, because it needs Qt
and this folder runs headless without PySide6.
"""

from __future__ import annotations

from dataloaderpp.ui.mapping_view import NO_ENVIRONMENT


def test_the_line_names_no_left_panel() -> None:
    assert "left panel" not in NO_ENVIRONMENT


def test_the_line_says_what_the_connect_card_says() -> None:
    assert NO_ENVIRONMENT.startswith("Connect an org to read its fields.")
    assert "Environment Manager" in NO_ENVIRONMENT
