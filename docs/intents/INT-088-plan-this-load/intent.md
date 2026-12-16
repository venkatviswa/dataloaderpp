# INT-088: Plan this load

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** CLI-05, QL-03, §11.2, AC-06, AC-11, AC-24, GUI-04
- **ADRs touched:** none
- **Size:** about a day
- **Status:** done
- **Mockup:** step-flow page of the mockup canvas (drawn Dec 16; approved by Venkat, "Looks good, build it", Dec 16)

## Why

Venkat, Dec 16 (15:29Z): "Same way validate to load?" Today the app can't send a mapped and validated table; the user guide sends people to `dlpp plan create` for that. Quick Load starts from a file instead.

## Scope

- Continue to Load from Validate opens Load with the validated table and the saved mapping version picked, in a Plan this load panel: object, operation, key, row counts, the API the router picks and why.
- Approval by typing, reusing Quick Load's approval screen, then Run through the same runner as `dlpp run` (INT-066), with the mapping version pinned (INT-068).
- Nothing is sent before the typed approval. Excluded rows are not sent and stay listed in the manifest.
- After INT-086 to INT-088: the README and user docs screenshots refreshed for the new step screens (Venkat, Dec 16: "Can we update Readme with screenshots as well once it's built").

## Out of scope

- A live run against an org, which is Venkat's (with INT-046).
- Changes to the plan format or the runner.

## Constraints

- No new library and no new icon file. Synthetic data only. No Salesforce call in tests.
- Every gate Quick Load keeps stays: plan hash, approval bound to the hash, production read-only by default.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Reuse Quick Load's approval screen rather than drawing a new one (Venkat, "All three", Dec 16).

## Open questions

- [x] Venkat's OK on the step-flow mockups ("Looks good, build it", Dec 16, 16:48Z).

## Done when

- [x] Continue to Load opens the plan panel with the validated table and mapping picked.
- [x] Typed approval then Run sends through the same runner, and nothing is sent without it.
- [x] README and user docs screenshots match the new screens.

## Files that change

- CHANGELOG.md
- README.md
- docs/ARCHITECTURE.md
- docs/FEATURES.md
- docs/GETTING_STARTED.md
- docs/TEST_PLAN.md
- docs/assets/screenshots/README.md
- docs/assets/screenshots/home.png
- docs/assets/screenshots/import-and-profile.png
- docs/assets/screenshots/load.png
- docs/assets/screenshots/map.png
- docs/assets/screenshots/prepare.png
- docs/assets/screenshots/quick-load.png
- docs/assets/screenshots/validate.png
- docs/delivery/intent-ledger.md
- docs/intents/INT-088-plan-this-load/intent.md
- docs/intents/INT-088-plan-this-load/evidence/README.md
- docs/intents/INT-088-plan-this-load/evidence/red-run.md
- docs/intents/INT-088-plan-this-load/evidence/gates.md
- docs/intents/INT-088-plan-this-load/evidence/screenshots/plan_load-standard-1440x900.png
- docs/intents/INT-088-plan-this-load/evidence/screenshots/plan_load-ready-standard-1440x900.png
- scripts/ui_screenshots.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/ui/help/GETTING_STARTED.md
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/plan_load_panel.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/validation_view.py
- tests/gui/test_plan_this_load.py
- tests/unit/test_plan_this_load.py
- tests/unit/test_validation_hand_off.py
- tests/unit/test_examples_tutorial.py

## What changes in each file

- `src/dataloaderpp/ui/validation_view.py`: `HandOff` and `ValidationPresenter.hand_off()`: only after a run with no row blocked, it keeps the clean rows as a new table and hands on that table, the run's mapping and version, and the count left out.
- `src/dataloaderpp/ui/quick_load_view.py`: `plan_validated()` starts Quick Load's flow at the check from that table, with the mapping's object, operation and upsert key; `plan_lines()` is the Plan this load summary, which the approval shows too.
- `src/dataloaderpp/ui/plan_load_panel.py` (new): `PlanLoadPanel`, the panel on the Load step: summary, load settings, Check and plan on a worker, safeguards, the code to type, and `run()`.
- `src/dataloaderpp/ui/jobs_page.py`: `set_plan_panel()` puts the panel above the job history.
- `src/dataloaderpp/ui/shell.py`: `plan_load=` builds the panel; Continue to Load calls `hand_off()` and opens Load; on Load the step footer's button is the panel's Run, with its note; the Load page scrolls when the panel is on it.
- `src/dataloaderpp/ui/app.py`: the app gives the window a second Quick Load presenter for the panel, over the same service, approval and runner.
- `scripts/ui_screenshots.py`: `--plan_load` renders the Load step with the panel, before and after the check.
- Docs: Features, Getting started, the README line on sending rows, Changelog, test plan, architecture and ledger; the help copies follow.
- Pictures: the README and `docs/assets/screenshots` pictures rendered again from the current screens, plus Validate, Load and Quick Load; `tests/unit/test_examples_tutorial.py` now expects the README's seven pictures.

## What changed from the plan

- The approval types Quick Load's code for the plan (as Quick Load does), not the environment name the mockup drew, so both ways of sending approve the same way.
- The rows count says "left out, listed in the manifest" for rows set aside in Validate, the words Validate's kept table already uses.
- Past jobs stay as the Load page's full job history under the panel rather than a strip; the page scrolls instead, so the window still fits 1440x900.
- The README's pictures are two rows of three: Home, Prepare and Map, then Validate, Load and Quick Load.
