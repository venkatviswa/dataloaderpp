# INT-054: UI polish pass

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** §3.2, NFR accessibility, GUI-01, GUI-06
- **ADRs touched:** none
- **Size:** two days part-time; one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/01-workspace-home.md, 02-environment-manager.md, 03-prepare.md (approved by Venkat on Dec 14; this intent restyles them, the layouts stay as approved)

## Why

On Dec 14 Venkat launched the window and said it doesn't feel polished or modern, and asked that it take its look from his story-mapper app: white and blue, pill-shaped blue buttons, card panels, generous spacing and the system font. He added this intent to the MVP the same evening ("Add INT-054") and approved bundling Lucide icons ("Yes, use Lucide").

## Scope

- `ui/skins.py`: three new color tokens per skin (hover, selected tint, primary hover), a spacing scale and a type scale, and one stylesheet with hover, pressed and focus states, pill buttons, cards, pill tabs and filter chips, roomier tables and headings sized from the window font.
- `ui/theme.py`: the Qt Fusion style for the whole app, so no widget falls back to the platform look under the stylesheet; the stylesheet follows the window font (font scale).
- `ui/icons/`: the Lucide SVGs the screens use, with Lucide's license, and the `ui.icons` package, which recolors an icon for each skin and state.
- `ui/components.py`: the shared parts later screens reuse: label, button (plain, primary, flat, icon), card panel, empty-state overlay for item views, and a row delegate that clamps long cells with the full text in a tooltip and marks the selected row with a tint and a left bar.
- `ui/shell.py`: rail with icons over the text, header and Home buttons with icons, cards, empty states, table look, widths that fit 1,440 px.
- `ui/environment_dock.py`: compact toolbar so the dock fits its 260 px, tree selection tint.
- `ui/data_page.py`: grid and profile panel look, icons, empty states.
- `ui/prepare_page.py`: minimum widths that fit 1,440 px with the dock and context pane open, icons, empty preview, step editor without the grey box.
- Screenshots of Home, Data and Prepare at 1,440 × 900 in all four skins, before and after, in `evidence/screenshots/`.

## Out of scope

- An icon-only rail: Venkat's question on it is still open; the rail keeps its text (mockup 01).
- New screens, new behavior, new text: this is a look pass. Every label, button and order stays as approved.
- Screens that don't exist yet (Map, Validate, Jobs and the rest): they use the shared parts when they are built.
- Pixel baselines for the screenshots: fonts differ per machine; the screenshots are evidence, not a gate.

## Constraints

- No new Python library. Lucide is SVG files (ISC; some icons MIT from Feather) rendered with QtSvg, which PySide6-Essentials already has.
- All four skins and solid Glass keep passing the contrast checks, now including the hover, selected and primary-hover colors (4.5:1, 7:1 in High contrast).
- Status stays words, never color alone (GUI-05); every icon sits beside text or has an accessible name and tooltip.
- The ui layer still reaches nothing but presenters (GUI-01); icons load through `importlib.resources`.
- Tests that must not change: every existing GUI test's assertions. Assertions that may change, and why: none.

## Decisions made before starting

- Lucide 1.91.0 from the npm registry (`lucide-static`), checked against the registry's sha512; only the icons used are copied, with the license file whole.
- Rail: icon above text, the checked page shows the selected tint, accent text and a left bar, not a filled block.
- Fusion is set on the application by the window (the app and the tests then look the same).
- Width at 1,440: dock at least 260, rail 88, context at least 240; Prepare's panels start at their drawn widths (290, 280) and can shrink to what their buttons need; no panel sets a fixed minimum width, because one made buttons clip.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/icons/*
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/app.py
- tests/unit/test_ui_skins.py
- tests/gui/test_ui_icons.py
- tests/gui/test_ui_components.py
- tests/gui/test_ui_polish.py
- scripts/ui_screenshots.py

## Departures

- Environment Manager (mockup 02): Expand all and Collapse all moved from the dock's top row to a row of their own above the tree; with them on the top row the dock needed about 300 px and the window went past 1,440.
- Prepare (mockup 03): Undo and Redo sit on a row under the steps title, and the preview header is two rows (title and Changed only, then the counts), for the same width reason.
- Prepare: the step editor's error box is hidden while it has no message; before, an empty yellow box showed under every editor.
- Check boxes keep Fusion's own look: any stylesheet rule on a check box makes Qt drop its tick box, so the stylesheet leaves them alone.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_skins.py | hover, selected and primary-hover tokens exist and pass contrast in every skin | AttributeError: no `hover` token |
| tests/unit/test_ui_skins.py | spacing and type scales; heading sizes follow the base font; stylesheet has hover, pressed and pill radius | ImportError: no `SPACING` |
| tests/gui/test_ui_icons.py | every icon the screens name is a plain SVG in the package with the license beside it; `icon()` gives a different pixmap per state | ModuleNotFoundError: `dataloaderpp.ui.icons` |
| tests/gui/test_ui_components.py | empty-state overlay shows on an empty view and hides once it has rows; delegate clamps a long cell and the tooltip has the full text | ModuleNotFoundError: `dataloaderpp.ui.components` |
| tests/gui/test_ui_polish.py | Fusion style after the window opens; rail buttons have an icon and text; tables show no grid | style is not fusion; icon is null |
| tests/gui/test_ui_polish.py | at 1,440 × 900 Home, Data and Prepare need no more than 1,440 px | Prepare needs 1,688 px |

## Done when

- [x] Home, Data and Prepare fit 1,440 × 900 with the dock and context pane open, in all four skins (test)
- [x] New tokens pass contrast in all four skins and solid Glass (test)
- [x] Before and after screenshots for all four skins in `evidence/screenshots/`
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Closed on local checks. Owed: the Linux, Windows and macOS CI run (GitHub Actions is stopped, `docs/delivery/ci-owed.md`) and Venkat's hand check of Home, Data and Prepare in the four skins on his Mac.
