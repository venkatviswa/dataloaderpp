# INT-104: Profile before the profile has run

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** EXP-02, EXP-05, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** board 21 "Profile: before the profile has run, cleaned up" on the mockup canvas, page "Screen cleanup (Dec 17)"; Venkat, Dec 17: "Good with mockups"

## Why

Venkat's hand test, Dec 17, after importing the clean accounts file: the Column profile listed Total rows, Filled, Missing, Unique, Duplicates and the other labels with no values beside them, Profile now sat at the bottom of the panel and was cut off, and the table's name showed twice (in the title and again in the table chooser next to the row count).

## Scope

- `ui/data_page.py`: until the table is profiled, the Column profile shows the column's name and kind, then a "No profile yet" card that says what Profile now does, with Profile now on it, then "What you'll see here" with grey placeholder bars for Filled, Missing, Unique, Duplicates and Formats in place of labels without values.
- `ui/data_page.py`: Profile now also sits beside the title, as the primary button, beside Import another file. After the profile it reads Profile again and is no longer primary.
- `ui/data_page.py`: Data quality, Review rows, Details, Add fix step and Exclude column show only after the profile.
- `ui/data_page.py`: the table chooser shows only when the workspace has more than one table.

## Out of scope

- What the profile counts, and how fast.
- The Import page (INT-103).

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- A column picked before the profile still names itself in the panel.

## Decisions made before starting

- The layout is the one on board 21, which Venkat approved.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/data_view.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/skins.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/gui/test_import_into_workspace.py`: after the first import the table chooser now stays hidden (one table), where INT-093's test expected it to show.
- `tests/gui/test_import_empty_state.py`: INT-103's test no longer expects Open in Prepare right after an import; it waits for the profile.
- `tests/unit/test_ui_data_view.py`: the no-profile note is now the card's line on what Profile now does.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_profile_before_run.py | Before the profile, the panel shows "No profile yet" with Profile now, and no stat label shows without a value | Labels without values |
| tests/gui/test_profile_before_run.py | Before the profile, Data quality and the fix buttons are hidden; after it they show and the counts have values | Shown before the profile |
| tests/gui/test_profile_before_run.py | Profile now beside the title is primary before the profile and reads Profile again after it | Button only at the panel's foot |
| tests/gui/test_profile_before_run.py | The table chooser is hidden with one table and shows with two | Shown with one table |

## Done when

- [x] The page matches board 21, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots of the page in the four skins in `evidence/screenshots/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Open in Prepare shows once the table is profiled, as on board 21; the footer's Continue to Prepare already waited for the profile (INT-087).
- The card's line leaves out the board's "It takes a few seconds for this table", which the page can't promise for every table.
- Import file reads Import another file once the workspace has a table.
