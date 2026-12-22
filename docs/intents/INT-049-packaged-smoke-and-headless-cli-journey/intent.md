# INT-049: Packaged smoke and headless CLI journey

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-06, GUI-07, CLI-15, CLI-16, CLI-17, AC-39, AC-40
- **ADRs touched:** none
- **Size:** one or two days part-time, with a live part run by Venkat
- **Status:** in progress (Dec 22: the parts that need no person or real machine are built; the live run and the packaged runs on Windows and macOS are Venkat's)
- **Mockup:** none

## Why

A person with only the command line installed can do the whole job, and the installed app starts and draws its screens on a real Windows and macOS machine.

## Scope

- On a machine with only the CLI installed (no PySide6), the AC-39 journey passes: create a client, environment and workspace, sign in with delegated `sf` CLI to a Developer Edition or scratch org, verify, import, map from a file, validate, plan, approve by typed confirmation and run a synthetic load, with documented exit codes at each step. The live part is run by Venkat.
- The installed Windows `dlpp.exe` writes to the terminal and the macOS `dlpp` runs from its documented path.
- Every MVP workbench step has a CLI or file-based path (CLI-15).
- The packaged smoke test (GUI-07) passes on the INT-046 preview builds on a real display on each target, automated where a runner allows and otherwise as the RELEASE.md checklist with evidence saved.
- The six GUI-06 screenshot comparisons match in light and dark themes within tolerance on Linux offscreen. AC-40 holds for the MVP screens.

## Out of scope

- Building the preview bundles themselves, which is INT-046.

## Constraints

- Synthetic data only. No client org.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The live part and the runs on real Windows and macOS machines are Venkat's.

## Open questions

- None.

## How it is checked

- AC-39, offline: `tests/unit/test_headless_cli_journey.py` runs the whole load through `dlpp` against a fake Developer Edition org (the delegated `sf` sign-in, describe, /limits and the one Collections write are made up), checking the documented exit code at each step: setup, sign-in confirmed by org ID, verify, import, a mapping file from a `.sdl` file, `validate --kind mapping`, plan create, run refused before approval (14), typed approval, run, job list and show, a second run refused (14). Also: approval with no terminal (14), a different org found by verify (12), a confirm-org that doesn't match (3).
- CLI-15: `docs/CLI_GUIDE.md` has the table "Every step from the command line"; `tests/unit/test_cli_coverage.py` checks every MVP step and tool has a row and every command a row names exists in `dlpp`.
- GUI-06: `tests/gui/test_screenshots.py` renders Home, the Environment Manager, the data grid, Validate, the load approval (code typed) and the Quick Load approval step through `scripts/ui_screenshots.py`, in the standard and dark skins at 1,280 by 800 with the bundled Inter font, and compares each with its baseline in `tests/gui/baselines/` within the INT-048 tolerance. The clock (Mar 2, 2026, 2:30 PM UTC), the time zone and new record IDs are fixed for the run, because the screens show times and IDs.
- GUI-07 on a runner: the INT-046 preview build's smoke run (`packaging/smoke_bundle.py`) on Windows and macOS. The steps in the window are Venkat's, in his run sheet.

## Departures

- The journey test sits in `tests/unit`, not `tests/e2e` as TEST_PLAN first said: the headless CI job runs `tests/unit` and `tests/security` without PySide6, and AC-39 is about a machine with only the command line, so that is where it proves something.
- The screenshots are 1,280 by 800 in two skins (standard and dark), the app's light and dark themes; High contrast and Glass are left out to keep the set small, as GUI-06 asks.
- The six screens reuse the scenes `scripts/ui_screenshots.py` already draws for evidence, so a screen and its picture can't drift apart.
- The screens are drawn once per run in a fresh Python process (`tests/gui/render_key_screens.py`). Drawn inside the full gate, after hundreds of other GUI tests, the text came out about 1% different from the same screens drawn alone, so the baselines would have depended on test order.
- The check that the command line never loads the GUI runs in every job, in a fresh process after offline commands, rather than only in the headless job where PySide6 can't be loaded anyway.

## Files that change

- tests/unit/test_headless_cli_journey.py
- tests/unit/test_cli_coverage.py
- tests/gui/test_screenshots.py
- tests/gui/render_key_screens.py
- tests/gui/harness/screenshots.py
- tests/gui/baselines/screen-home-standard.png
- tests/gui/baselines/screen-home-dark.png
- tests/gui/baselines/screen-environments-standard.png
- tests/gui/baselines/screen-environments-dark.png
- tests/gui/baselines/screen-data_grid-standard.png
- tests/gui/baselines/screen-data_grid-dark.png
- tests/gui/baselines/screen-validate-standard.png
- tests/gui/baselines/screen-validate-dark.png
- tests/gui/baselines/screen-load_approval-standard.png
- tests/gui/baselines/screen-load_approval-dark.png
- tests/gui/baselines/screen-quick_load-standard.png
- tests/gui/baselines/screen-quick_load-dark.png
- docs/CLI_GUIDE.md
- docs/TEST_PLAN.md
- docs/intents/INT-049-packaged-smoke-and-headless-cli-journey/intent.md
- docs/intents/INT-049-packaged-smoke-and-headless-cli-journey/evidence/red-run.md
- docs/intents/INT-049-packaged-smoke-and-headless-cli-journey/evidence/gates.md
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- docs/delivery/run-sheet-0.4.0.md
- CHANGELOG.md
- BUILD_STATUS.md

## Done when

- [ ] The AC-39 journey passes with the CLI alone (offline against a fake org: done; live on a Developer Edition org: Venkat's).
- [ ] The packaged smoke test passes on both targets.
- [x] The GUI-06 screenshot comparisons match (here; first CI run owed).
