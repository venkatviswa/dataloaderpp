# INT-056: Design system and Data Explorer redesign

- **Release:** 0.3.0 (visual standard, first slice)
- **SPEC IDs:** §3.2, GUI-01, GUI-03, GUI-05, EXP-02, EXP-05, NFR accessibility
- **ADRs touched:** none
- **Size:** one day; a design package, a grid package, one page rebuilt
- **Status:** done (Venkat's acceptance of the look still open)
- **Mockup:** reviews/2026-12-15-visual-redesign/03-Data-Explorer (the outside concept Venkat made the visual standard on Dec 15, 2026; it replaces mockups 02 to 04 for look)

## Why

Venkat found the screens plain and dated. He sent an outside review with concept screens and said "Yes do icons / Yes use the new font / Yes mark as standard". This builds the design system the concept rests on and the first screen in it, the Data Explorer, so he can accept the look before it spreads.

## Scope

- `ui/design/tokens.py` (Qt-free): spacing (4, 8, 16, 24), sizes (radius 8, controls 36, toolbar 56, inspector 280 to 320, grid rows 36 and 28, grid header 44), the type scale (24/18/16/14/13/12) as text roles, density.
- `ui/design/typography.py`: Inter bundled in `ui/fonts/` and registered at start-up by `ui/app.py`; the Data Explorer uses Inter at the application size, the system font as fallback. Other screens keep the system font until their own redesign intents.
- `ui/skins.py`: the review's palette for Standard and Dark (slate and blue), `success` and `danger` tokens in every skin, radius 8, 36-pixel controls, label roles (pageTitle, section, panel, supporting, overline, value), inspector, separator, flat grid and bar-list rules, the page mark.
- `ui/grid/`: `GridTableModel` moved here with column meta (`META_ROLE`), a missing-value role and right-aligned numbers; `GridHeader` paints each column's type icon, bold name and a quality bar (filled, flagged, missing) and underlines the selected column; `GridDelegate` tints the selected column and mutes nulls and blanks; `MetricBar` and `BarListDelegate` for the inspector; `GridColors` per skin. No widget per cell.
- `ui/data_view.py`: `ColumnKind` and `column_kind`, `ColumnMeta` per column (kind, filled and flagged shares, tooltip), `title_text`, `meta_text`, `kind_text`, `stat_rows`, `format_bars`, `column_issues`.
- `ui/data_page.py`: the Data Explorer laid out as the concept: page mark, title and size line, table picker, Open in Prepare as the one primary action; a toolbar with search (magnifier inside), Filter, Sort menu, Columns and More (Re-import, still off with its reason); the flat grid; an inspector with the column's name, kind, quality bar, figures, formats as bars, data quality findings, advice, Add fix step, Exclude column and Profile again.
- `ui/theme.py`: repaints the grid header, cells, bars, page mark and search magnifier per skin.
- `ui/shell.py`: the Data and Profile pages hide the Environment Manager and Context docks and put them back on leaving or closing.
- `ui/icons/`: eleven Lucide icons from the same tarball (type icons, search, sort, page mark, arrow).
- `scripts/ui_screenshots.py --explorer`: the Data Explorer over 5,000 made-up accounts at 1280x800, 1440x900 and 1920x1080 in all four skins.
- `docs/standards/profile-d-desktop.md`: the Visual design system section and its definition-of-done items (Venkat: "Can you update the pyside6 guidance Md file accordingly too").

## Out of scope

- Every other screen in the new look (Home, Environment Manager drawer, Prepare, SOQL, Connections, Mapping, Validation, Jobs, Advisor, Quick Load): one intent each from INT-057, after Venkat accepts this one (BACKLOG).
- The header bar and status bar restyle, page numbers in the pager, the source file name in the title (TableChoice does not carry it): BACKLOG.
- Density switch in Settings: the token is there, the switch is not.

## Constraints

- No new Python library. Inter is a font asset Venkat approved; Lucide icons were approved on Dec 14.
- Services, models, virtualized grid, keyboard navigation (Tab leaves the grid, arrows move), accessible names and High contrast stay; every skin keeps its contrast tests.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_ui_polish.py`, `tests/gui/test_shell.py`. Assertions that may change, and why: in `tests/unit/test_ui_skins.py` the Standard palette values, the pill radius (8, was 16) and how Standard panels stand apart (by border now, the concept's flat surfaces); in `tests/gui/test_data_page.py` the header text (the kind moved into the painted icon and tooltip), the column title (name only, kind on the line under it) and Re-import (a menu action, no longer a button).

## Decisions made before starting

- The concept replaces mockups 02 to 04 as the visual standard (Venkat, Dec 15, 2026).
- The rail stays icons only (Venkat, Dec 15, 2026).
- Inter is bundled as static TTF cuts under OFL 1.1 (Venkat, Dec 15, 2026).
- The new palette applies to every screen at once through the skins; only the Data Explorer gets the new layout and Inter in this intent.
- The title shows the table's kind (Imported table, Transformed table) until a table carries its file name.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/design/**
- src/dataloaderpp/ui/grid/**
- src/dataloaderpp/ui/fonts/**
- src/dataloaderpp/ui/icons/**
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/data_view.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/theme.py
- scripts/ui_screenshots.py
- tests/gui/test_data_explorer.py
- tests/gui/test_data_page.py
- tests/unit/test_ui_data_view.py
- tests/unit/test_ui_design_tokens.py
- tests/unit/test_ui_skins.py

## Departures

- `src/dataloaderpp/ui/query_page.py`: imports `GridTableModel` from its new home in `ui/grid/model.py`; no behavior change.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_design_tokens.py | spacing, sizes, type scale, point sizes follow the application font | module missing |
| tests/unit/test_ui_data_view.py | title and size line, column kinds and quality shares, inspector figures, format bars match format rows, issues of the selected column | `ColumnKind` missing |
| tests/gui/test_data_explorer.py | one primary action, header meta per column, numbers right and missing marked, selected column underlined and tinted, formats as bars, inspector width, More menu, Sort menu, repaint per skin, docks hidden and restored, Inter bundled | module missing |

## Done when

- [x] Tokens, typography and the grid components exist and are used by the Data Explorer
- [x] The Data Explorer matches the concept's layout over 5,000 synthetic rows
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests; High contrast keeps its look
- [x] profile-d-desktop.md has the Visual design system section and its definition-of-done items
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
Owed by Venkat, not part of closing: his acceptance of the look, which INT-057 waits for.
