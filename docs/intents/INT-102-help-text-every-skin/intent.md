# INT-102: Help text readable in every skin

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** two hours
- **Status:** done
- **Mockup:** none; a bug fix to the Help windows (INT-084) and the skins (INT-055)

## Why

Venkat's hand test, Dec 17, Glass skin on macOS: the user guide showed a black page, and its text appeared only when he selected it. The skin's stylesheet gives text its dark color but sets no background for rich-text views (`QTextBrowser`), and a dialog is a window of its own, so the page took the desktop's dark-mode base color: dark text on black. About's third-party notices use the same kind of view.

## Scope

- `ui/skins.py`: rich-text views (`QTextEdit` and `QTextBrowser`) take the skin's solid panel color, text color, border and selection colors, as plain-text views already do.
- `ui/help_dialogs.py` only if a dialog also needs the skin's palette.

## Out of scope

- The guide's words and pages.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Text contrast 4.5:1 (7:1 in High contrast), as INT-055 set.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/help_dialogs.py
- src/dataloaderpp/ui/shell.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `src/dataloaderpp/ui/theme.py`: gains `apply_app_palette`, called from `apply_skin`. The page's background came from the stylesheet fix alone, but the links stayed the desktop's blue (unreadable on the Dark and High contrast pages), because a style sheet fills the roles it doesn't set from the app's palette.
- `src/dataloaderpp/ui/help_dialogs.py`: needed no change.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_help_contrast.py | With the desktop in dark mode, the user guide's page and About's notices, drawn in each of the four skins, have text that contrasts 4.5:1 with the page (7:1 in High contrast) | Dark text on a black page |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The test also checks the guide's link color against its page.
