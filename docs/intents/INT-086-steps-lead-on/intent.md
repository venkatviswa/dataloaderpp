# INT-086: Steps lead on

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01, GUI-04
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** done
- **Mockup:** Step flow (Dec 16) page of the mockup canvas, boards 11 to 14; approved Dec 16

## Why

Venkat, Dec 16 (15:29Z): "So once mapping is done there is no continuity to validate screen ? Same way validate to load?" Only Prepare has a Continue button today; Map has none, and Validate's "Go to load" is always off. He chose all three proposed intents ("All three", 15:48Z).

## Scope

- Every step page has a Continue button in the same place, naming the next step: Import to Profile, Profile to Prepare, Prepare to Map (the INT-079 button moves to the shared place), Map to Validate, Validate to Load.
- Continue stays off until the step is done, and its tooltip says what is left, in one line.
- Validate's always-off "Go to load" becomes Continue to Load, on when no row is blocked (excluded rows go to the manifest).
- The step strip stays clickable and every step opens. A step whose earlier work is missing opens with a one-line note naming what is missing and a button to that step.
- Continue keeps the workspace and the table that is open.

## Out of scope

- The strip's look, icons and names (INT-087).
- What the Load page does with the validated table (INT-088).

## Constraints

- No new library and no new icon file. Synthetic data only. No Salesforce call.
- No button sends rows or approves a load.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Every step stays open, like the rail; a missing step gets a note and a button, not a lock (Venkat, "All three", Dec 16).
- Mockups first; the screens are held until Venkat says they look right.

## Open questions

- [x] Venkat's OK on the step-flow mockups: "Looks good, build it" (Dec 16, 16:48Z).

## Done when

- [x] Each of the five step pages leads to the next with one Continue button in the same place.
- [x] Continue is off with a reason until its step is done.
- [x] A step opened early shows what is missing and a button to it.

## Files that change

- CHANGELOG.md
- docs/ARCHITECTURE.md
- docs/FEATURES.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-086-steps-lead-on/evidence/README.md
- docs/intents/INT-086-steps-lead-on/evidence/red-run.md
- docs/intents/INT-086-steps-lead-on/evidence/screenshots/map-footer-standard-1440x900.png
- docs/intents/INT-086-steps-lead-on/evidence/screenshots/prepare-footer-standard-1440x900.png
- docs/intents/INT-086-steps-lead-on/evidence/screenshots/validate-footer-standard-1440x900.png
- docs/intents/INT-086-steps-lead-on/intent.md
- scripts/ui_screenshots.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/step_flow.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/validation_view.py
- tests/gui/test_continue_to_map.py
- tests/gui/test_shortcuts.py
- tests/gui/test_steps_lead_on.py
- tests/gui/test_validation_page.py
- tests/unit/test_step_flow.py
- tests/unit/test_ui_prepare_view.py
- tests/unit/test_validation_view.py
- docs/intents/INT-086-steps-lead-on/evidence/gates.md

## What changes in each file

- `src/dataloaderpp/ui/step_flow.py` (new, Qt-free): `lead()` and `gap()`, the footer's words and rules.
- `src/dataloaderpp/ui/shell.py`: the step footer (`stepFooter`, `stepFooterNote`, `stepContinue`) under the pages and the gap bar (`stepGap`, `stepGapNote`, `stepGapButton`) under the strip; both follow every page change.
- `src/dataloaderpp/ui/data_page.py`, `prepare_page.py`, `mapping_page.py`, `validation_page.py`: a `changed` signal after each refresh. Prepare's own Continue to Map and Validate's Go to load are removed.
- `src/dataloaderpp/ui/mapping_view.py`: `unsaved` and `to_review()` for the footer.
- `src/dataloaderpp/ui/prepare_view.py` and `validation_view.py`: `map_note()`, `load_button()` and `LOAD_LATER` removed.
- `scripts/ui_screenshots.py`: every window counts saved mappings, as the app does, so the strip and the footer show Map as done.
- Tests: `tests/unit/test_step_flow.py`, `tests/gui/test_steps_lead_on.py` (new); `test_continue_to_map.py`, `test_validation_page.py`, `test_shortcuts.py`, `test_validation_view.py`, `test_ui_prepare_view.py` updated.

## What changed from the plan

- Prepare's Continue is on once Prepare has stored a prepared table (Replay all) or was skipped on the way; before that it is off, where INT-079 let it open Map with the raw table. A table that needs no recipe still opens Map from the rail or the strip.
- A step skipped on the way (a later step is done) leads on like a done one, so an old workspace isn't stuck.
- Validate's Continue to Load opens the Load page as it stands; planning the load there is INT-088.
