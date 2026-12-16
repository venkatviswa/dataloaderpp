# INT-073: Windows layout checks at supported sizes

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-02, GUI-05, NFR accessibility
- **ADRs touched:** none
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** every page of the main window at 1280x800, 1440x900 and 1920x1080 in the four skins (it looks the same, apart from the menu buttons lining up with the buttons beside them)

## Why

The Dec 15 outside review of 19b96a9 (`docs/delivery/review-2026-12-15-execution.md`, finding 6, P2) pointed out that the GUI tests ignore the Windows notice "QWindowsWindow::setGeometry: Unable to set geometry" (added in INT-067), so clipping could pass unseen on Windows. Checked in the code: the only layout check at a supported size, the 1440 check in `tests/gui/test_ui_polish.py`, skipped its size and clip checks on any screen narrower than 1440, which is every Windows and macOS CI runner. GitHub's Windows runners have a fixed 1024x768 screen, so a top-level window can't be made larger there. Venkat asked for the review's findings to be built as intents once the existing set was done (Dec 15, 19:48Z), in this order (20:08Z, "Yes, that order").

## Scope

- `tests/gui/harness/layout.py`: `hosted()` makes the main window a child of a small top-level host and fixes it at the size asked for. A child widget is never fitted to the screen, so the layout runs at exactly that size on Linux, Windows and macOS. `clipped()` names every visible button with less room than it needs (bounded by its own maximum, as a layout does), and every button outside a scroll area that runs past the window's edge.
- `tests/gui/test_layout_sizes.py`: every page of the window (all rail pages but Privacy, which opens its own window, plus Environments) at 1280x800, 1440x900 and 1920x1080, in the Standard, Dark, High contrast and Glass skins, with real presenters on synthetic data: the window's minimum fits, the window is drawn at exactly that size, and nothing is clipped. A check of the check itself: a squeezed button and one past the edge are named.
- `tests/gui/test_ui_polish.py`: the 1440 check is hosted, so it no longer skips on a smaller screen, and it now checks height and the window edge too.
- The new check found one real fault, fixed here: menu buttons with the arrow in their text (Sort, Columns, More, + Add, + Add step) were 3 px taller than the push buttons beside them, and in Prepare the "+ Add step" button was squeezed 3 px short by its row. Qt's style sheet adds 3 px to every styled tool button; `ui/skins.py` now caps these buttons at the control height, so they line up and fit.
- `tests/gui/conftest.py`: the comment on the ignored notice says why it can't hide clipping now.

## Out of scope

- Changing the CI runner's screen resolution (not reliable on GitHub's Windows runners).
- Dialogs and the Privacy window (sized to their contents, checked by their own tests).
- Screenshot comparison at each size.

## Constraints

- No new library. Synthetic data only. No Salesforce call in tests.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Some good feedback to break into intents. Once the existing set is done" (Dec 15, 19:48Z); "Yes, that order" (20:08Z).

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/skins.py
- tests/gui/harness/layout.py
- tests/gui/test_layout_sizes.py
- tests/gui/test_ui_polish.py
- tests/gui/conftest.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_layout_sizes.py | every page at 1280x800, 1440x900 and 1920x1080 in the four skins: the minimum fits, the window is drawn at that size, no button is squeezed or past the edge; Jobs and Quick Load the same; the host keeps the size on a small screen; the check names a squeezed button and one past the edge | Prepare's "+ Add step" button is 3 px shorter than it needs, at every size and in every skin |

## Done when

- [x] Every page is checked at the three supported sizes on every platform, with no skip for a small screen
- [x] The ignored Windows notice can't hide clipping
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
