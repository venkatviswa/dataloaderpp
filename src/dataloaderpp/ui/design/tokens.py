"""Design tokens (INT-056): sizes, spacing, corner radii and the type scale, in logical
pixels. No Qt here, so the values are tested without a display. Grid density is the saved
preference's enum (INT-075).

Values follow the approved visual standard (the Dec 15, 2026 concept and review in
``reviews/2026-12-15-visual-redesign``): 8, 16 and 24 px spacing, 8 px corners, 36 px
controls, a 56 px toolbar, a 280 to 320 px inspector and 36 or 28 px grid rows. Colors
live with each skin in `ui.skins`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dataloaderpp.core.preferences import GridDensity


@dataclass(frozen=True, slots=True)
class Spacing:
    """Gaps in pixels: between parts of a control, between controls, between sections,
    and around a page."""

    tight: int = 4
    component: int = 8
    section: int = 16
    page: int = 24


@dataclass(frozen=True, slots=True)
class Sizes:
    """Fixed sizes in pixels."""

    radius: int = 8
    radius_small: int = 6
    control: int = 36
    toolbar: int = 56
    inspector: int = 300
    inspector_min: int = 280
    inspector_max: int = 320
    row_comfortable: int = 36
    row_compact: int = 28
    #: The grid header: a line for the type icon and name, and the quality bar under it.
    grid_header: int = 44
    quality_bar: int = 3
    metric_bar: int = 6
    icon: int = 16


#: Grid density (INT-075) is the saved preference, so the tokens use its enum.
Density = GridDensity


class TextRole(StrEnum):
    """A label's role; the stylesheet sizes and weights each one."""

    PAGE_TITLE = "pageTitle"
    #: A key number on a tile (INT-074).
    METRIC = "metric"
    SECTION = "section"
    PANEL = "panel"
    BODY = "body"
    GRID = "grid"
    SUPPORTING = "supporting"
    OVERLINE = "overline"


@dataclass(frozen=True, slots=True)
class TypeStep:
    pixels: int
    weight: int


#: The type scale in pixels at the standard 14 px body; screens scale it from the window
#: font, so the user's font size still applies. INT-074 (the Dec 15 outside review): page
#: titles and key numbers at 28 px, supporting text at 13 px so it reads more easily.
TYPE: Final[dict[TextRole, TypeStep]] = {
    TextRole.PAGE_TITLE: TypeStep(28, 600),
    TextRole.METRIC: TypeStep(28, 600),
    TextRole.SECTION: TypeStep(18, 600),
    TextRole.PANEL: TypeStep(16, 600),
    TextRole.BODY: TypeStep(14, 400),
    TextRole.GRID: TypeStep(13, 400),
    TextRole.SUPPORTING: TypeStep(13, 400),
    TextRole.OVERLINE: TypeStep(12, 600),
}
BODY_PIXELS: Final = TYPE[TextRole.BODY].pixels

SPACE: Final = Spacing()
SIZE: Final = Sizes()


def row_height(density: Density, comfortable: int = SIZE.row_comfortable) -> int:
    """A grid's row height: its own ``comfortable`` height, or compact, which takes the
    tokens' gap (36 to 28 px) off it (INT-075)."""
    if density is Density.COMFORTABLE:
        return comfortable
    return comfortable - (SIZE.row_comfortable - SIZE.row_compact)


def point_size(role: TextRole, body_pt: float) -> float:
    """``role``'s point size when the body text is ``body_pt``, to the nearest half point."""
    return round(body_pt * TYPE[role].pixels / BODY_PIXELS * 2) / 2
