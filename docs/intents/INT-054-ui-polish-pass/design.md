# INT-054 design

## Problem

The app worked but looked unfinished: native widgets under a thin stylesheet, no icons, no hover or pressed states, no spacing or type scale, a default font and cramped tables. Mockups 01-03 and Venkat's story-mapper app set the look: white and blue, pill buttons, cards, generous spacing.

## Options considered

| Option | For | Against |
|---|---|---|
| Per-widget styling in each page | Small steps | Drifts between pages; every new screen repeats it |
| A Qt theme library (qt-material and similar) | Quick | New library needing his yes; its look is not the mockups'; fights the four skins |
| Fusion + one stylesheet built from the skin tokens, shared components | One source of truth; works for all four skins; no new library | Qt stylesheet quirks (check boxes, minimum widths) need care |

## Chosen approach

Fusion is the base style on every platform. `skins.stylesheet()` builds one stylesheet from each skin's tokens plus three new state tokens (`hover`, `selected`, `accent_hover`), a spacing scale (4 to 24) and a type scale (small, body, heading, title from the base point size). `ui/components.py` holds the shared pieces (pill and icon buttons, cards, the empty-state overlay, the row delegate and `style_table`). Lucide SVGs ship in `ui/icons/` and are recoloured per state by `theme.recolor()` when the skin changes.

## Interfaces

- `skins.SPACING`, `skins.TYPE_SCALE`, `skins.PILL_RADIUS`, `skins.font_sizes(base_pt) -> dict[str, float]`, `skins.stylesheet(skin, *, base_pt=10.0) -> str`
- `icons.NAMES`, `icons.RAIL`, `icons.svg_bytes(name, color) -> bytes`, `icons.icon(name, color, *, checked=None, disabled=None, size=20) -> QIcon`
- `theme.use_fusion()`, `theme.recolor(root, skin)`
- `components.button(...)`, `icon_button(...)`, `card(...)`, `set_icon(...)`, `EmptyState`, `attach_empty_state(view, title, hint) -> EmptyState`, `RowDelegate`, `style_table(view, *, row_numbers=False)`
- `scripts/ui_screenshots.py --out DIR [--skins ...]`

## Risks and how the tests cover them

- Contrast drops on hover or selection: every new pair is in `text_pairs` and checked at 4.5:1 in all skins and solid Glass (`test_ui_skins.py`).
- Panels push the window past 1,440 or buttons clip: `test_ui_polish.py` checks Home, Data and Prepare in all four skins for width and for any visible button narrower than it needs.
- An icon goes missing from the bundle or the license is dropped: `test_ui_icons.py`.
- The window's minimum height grows (the rail with icons): the existing geometry test still passes; the rail scrolls instead.
