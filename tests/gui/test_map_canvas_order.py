"""INT-100: the Connect view's arrows can be followed (Venkat's hand test, Dec 17).

After Auto-suggest the arrows ran from the columns to fields listed alphabetically, so
most lines crossed. Linked fields now come first, in the order of their columns, and
picking a link or a column fades every other arrow.
"""

from __future__ import annotations

import pytest
from pytestqt.qtbot import QtBot

from dataloaderpp.ui.mapping_canvas import Link, MapCanvas
from dataloaderpp.ui.mapping_view import TargetField

SOURCES = (("Account Name", 1), ("Phone Number", 1), ("City", 1), ("Notes", 0))
FIELDS = tuple(
    TargetField(name=name, label=name, type="string", required=False)
    for name in ("AccountNumber", "BillingCity", "Description", "Name", "Phone", "Website")
)
LINKS = (
    Link("Account Name", "Name", "ok"),
    Link("Phone Number", "Phone", "review"),
    Link("City", "BillingCity", "review"),
)


@pytest.fixture
def canvas(qtbot: QtBot) -> MapCanvas:
    made = MapCanvas()
    qtbot.addWidget(made)
    made.resize(900, 600)
    made.show()
    qtbot.waitExposed(made)
    return made


def _fields(canvas: MapCanvas) -> list[str]:
    return [canvas.fields.item(i).text() for i in range(canvas.fields.count())]


def test_linked_fields_come_first_in_the_order_of_their_columns(canvas: MapCanvas) -> None:
    canvas.show_mapping(SOURCES, FIELDS, LINKS, None, None)
    assert _fields(canvas) == [
        "Name",
        "Phone",
        "BillingCity",
        "AccountNumber",
        "Description",
        "Website",
    ]


def test_with_no_links_the_fields_keep_their_order(canvas: MapCanvas) -> None:
    canvas.show_mapping(SOURCES, FIELDS, (), None, None)
    assert _fields(canvas) == [f.name for f in FIELDS]


def test_a_search_still_filters_the_reordered_list(canvas: MapCanvas) -> None:
    canvas.field_search.setText("city")
    canvas.show_mapping(SOURCES, FIELDS, LINKS, None, None)
    shown = [
        canvas.fields.item(i).text()
        for i in range(canvas.fields.count())
        if not canvas.fields.item(i).isHidden()
    ]
    assert shown == ["BillingCity"]


def test_nothing_picked_shows_every_arrow_at_full_strength(canvas: MapCanvas) -> None:
    canvas.show_mapping(SOURCES, FIELDS, LINKS, None, None)
    assert [canvas.lane.faded(link) for link in LINKS] == [False, False, False]


def test_picking_a_link_fades_the_others(canvas: MapCanvas) -> None:
    canvas.show_mapping(SOURCES, FIELDS, LINKS, ("Phone Number", "Phone"), None)
    assert [canvas.lane.faded(link) for link in LINKS] == [True, False, True]


def test_picking_a_column_fades_the_arrows_of_other_columns(canvas: MapCanvas) -> None:
    canvas.show_mapping(SOURCES, FIELDS, LINKS, None, "City")
    assert [canvas.lane.faded(link) for link in LINKS] == [True, True, False]
