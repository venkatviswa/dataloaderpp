"""INT-056: the design tokens are plain values a screen and the stylesheet share.

Spacing on the 8-pixel grid, the sizes from the standard (36-pixel controls and grid rows,
a 280 to 320-pixel inspector, a 56-pixel toolbar) and the Inter type scale, with point
sizes that follow the window font so a larger system font scales every role.
"""

from __future__ import annotations

import pytest

from dataloaderpp.ui.design.tokens import (
    BODY_PIXELS,
    SIZE,
    SPACE,
    TYPE,
    Density,
    TextRole,
    point_size,
    row_height,
)


def test_spacing_keeps_to_the_eight_pixel_grid() -> None:
    assert (SPACE.tight, SPACE.component, SPACE.section, SPACE.page) == (4, 8, 16, 24)


def test_sizes_match_the_standard() -> None:
    assert SIZE.radius == 8
    assert SIZE.control == 36
    assert SIZE.toolbar == 56
    assert SIZE.inspector_min <= SIZE.inspector <= SIZE.inspector_max
    assert (SIZE.inspector_min, SIZE.inspector_max) == (280, 320)
    assert row_height(Density.COMFORTABLE) == 36
    assert row_height(Density.COMPACT) == 28


def test_the_type_scale_steps_down_from_the_page_title() -> None:
    pixels = [TYPE[role].pixels for role in TextRole]
    # INT-074: bigger page titles and key numbers, and 13 px supporting text.
    assert pixels == [28, 28, 18, 16, 14, 13, 13, 12]
    assert pixels == sorted(pixels, reverse=True)
    assert TYPE[TextRole.BODY].pixels == BODY_PIXELS
    assert TYPE[TextRole.PAGE_TITLE].weight > TYPE[TextRole.BODY].weight


@pytest.mark.parametrize(("body_pt", "title_pt"), [(10.5, 21.0), (14.0, 28.0)])
def test_point_sizes_follow_the_window_font(body_pt: float, title_pt: float) -> None:
    assert point_size(TextRole.BODY, body_pt) == body_pt
    assert point_size(TextRole.PAGE_TITLE, body_pt) == title_pt


def test_text_roles_are_the_stylesheet_names() -> None:
    assert TextRole.PAGE_TITLE.value == "pageTitle"
    assert {role.value for role in TextRole} >= {"pageTitle", "metric", "section", "supporting"}


def test_compact_is_eight_pixels_under_a_grids_own_height() -> None:
    # INT-075: a grid keeps its own comfortable height; compact takes the tokens' gap off it.
    assert row_height(Density.COMFORTABLE, 40) == 40
    assert row_height(Density.COMPACT, 40) == 32
    assert row_height(Density.COMPACT, 58) == 50
    assert SIZE.row_comfortable - SIZE.row_compact == 8
