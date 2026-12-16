# INT-087: One look for the steps

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** done
- **Mockup:** step-flow page of the mockup canvas (drawn Dec 16; approved by Venkat: "Looks good, build it", Dec 16, 16:48Z)

## Why

Venkat, Dec 16 (15:29Z): "can you tighten up the screens and transition clearly with respect to the icons , tool tips and the wizard should all be consistent." Today the strip shows plain circles with no icons, Import and Load use different icons on the rail and on their page titles, and the Import and Profile rail buttons open the same page.

## Scope

- The step strip shows each step's rail icon and number, done steps with a check, the next step marked, and one "here" mark for the page that is open, in the approved mockup's pill style.
- One name per step across the rail tooltip, the strip, the page title and the Continue button: Import, Profile, Prepare, Map, Validate, Load.
- One icon per step on the rail, the strip and the page title, from the bundled set only: Load uses `upload`; Import uses one icon everywhere (`file-text`).
- Each step's tooltip says the same thing everywhere: "Step N of 6: Name", then what it does.

## Out of scope

- Continue buttons (INT-086) and the Load page's plan panel (INT-088).
- New icon files.

## Constraints

- No new library and no new icon file. Synthetic data only.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The app follows the approved mockup's step look, with bundled icons only (Venkat, "All three", Dec 16).

## Open questions

- [x] Venkat's OK on the step-flow mockups: "Looks good, build it" (Dec 16, 16:48Z).

## Done when

- [x] Rail, strip, title and Continue use the same name and icon for every step.
- [x] The strip shows icons and numbers with one "here" mark.

## Files that change

- CHANGELOG.md
- docs/ARCHITECTURE.md
- docs/FEATURES.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-087-one-look-for-the-steps/evidence/README.md
- docs/intents/INT-087-one-look-for-the-steps/evidence/red-run.md
- docs/intents/INT-087-one-look-for-the-steps/evidence/screenshots/home-quick-import-standard-1440x900.png
- docs/intents/INT-087-one-look-for-the-steps/evidence/screenshots/import-strip-standard-1440x900.png
- docs/intents/INT-087-one-look-for-the-steps/evidence/screenshots/map-strip-standard-1440x900.png
- docs/intents/INT-087-one-look-for-the-steps/intent.md
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/icons/__init__.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/step_strip.py
- tests/gui/test_shell.py
- tests/gui/test_step_look.py
- tests/gui/test_step_strip.py
- docs/intents/INT-087-one-look-for-the-steps/evidence/gates.md

## What changes in each file

- `src/dataloaderpp/ui/home_view.py`: `STEP_ICONS`, `step_name()` and `step_tip()`, the one icon, name and tooltip per step.
- `src/dataloaderpp/ui/step_strip.py` (new): `StepStrip`, the strip as the mockup's pills, with a tooltip per pill.
- `src/dataloaderpp/ui/shell.py`: the page strip is a `StepStrip`; rail step buttons take `step_name()` and `step_tip()`; each step page's mark takes its step's icon and tooltip, and the Data page's mark follows Import or Profile; Home's quick import wears Import's icon.
- `src/dataloaderpp/ui/icons/__init__.py`: the rail's Import button uses `file-text` and Load uses `upload`.
- `src/dataloaderpp/ui/jobs_page.py`: the Load page mark uses `upload`.
- Tests: `tests/gui/test_step_look.py` (new); `tests/gui/test_step_strip.py` and `tests/gui/test_shell.py` read "Step N of 6".

## What changed from the plan

- Import and Profile still share one page, and its title stays the table's name (the explorer Venkat liked on Dec 15). Only the page mark and its tooltip switch between Import's icon and Profile's, following the rail button used.
- Home's Continue card keeps its own large tracker; the new pill look is the strip above the step pages.
- Home's Choose file… button uses the open-folder icon, so the upload icon means Load only.
