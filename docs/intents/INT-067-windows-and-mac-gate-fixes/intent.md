# INT-067: Windows and macOS gate fixes

- **Release:** 0.1.0 (Foundation exit gate: gates green on Windows x64 and macOS arm64)
- **SPEC IDs:** STD-01, NFR accessibility, GUI-02, GUI-05, EXP-01, EXP-07, AC-34
- **ADRs touched:** none
- **Size:** about two hours; small fixes in three source files and three test files
- **Status:** done on local checks; a Windows and macOS CI run must confirm it, and may show failures the Windows crash hid
- **Mockup:** none

## Why

The repository went public on Dec 15, so GitHub Actions runs again. The Gate run on 63c2226 (run 49611573488, dispatched, no push) passed on Linux and failed on Windows and macOS. Every tag waits on all three platforms. Venkat said on Dec 15 at 18:17Z to fix these as their own intent right after Quick Load ("Yes, after Quick Load").

| Platform | Failure | Cause |
|---|---|---|
| Windows | "Windows fatal exception: stack overflow" in `tests/unit/test_row_groups.py`, which ended the test run, the headless CLI job included | The Parquet import's text size check summed every column in one SQL expression; 1,000 terms overflow the parser's stack on Windows' smaller thread stack, and past 1,000 DuckDB refuses the depth on every platform (the BACKLOG row "Parquet import of very wide files") |
| Windows | mypy: unused `type: ignore` at `infrastructure/system_memory.py:72` | `ctypes.WinDLL` exists in the Windows stubs, so the ignore that Linux needs is unused there |
| macOS | 16 Tab tests: every drop-down unreachable by Tab | macOS asks Qt to tab between text fields only, and Qt gives a drop-down Tab focus alone there |
| macOS | 2 Connect view tests: the second drag lands nowhere | The test computed a field's middle without scrolling it into view; the Mac runner's smaller screen and taller rows put the field below the fold |
| macOS | 4 tests: the window is 1,306 points wide, not 1,440 | The Mac runner's screen is narrower than 1,440 points, and macOS keeps a window inside its screen |

## Scope

- `engines/parquet_import.py`: the text size check asks for one sum per column in one flat select list and adds them in Python. Any width imports; the size limit is unchanged.
- `infrastructure/system_memory.py`: the ignore names `unused-ignore` too, so mypy is clean on Linux, Windows and macOS.
- `ui/theme.py`: `use_fusion` sets Tab to reach every control on every platform, and a polished drop-down gets strong focus if the platform gave it Tab focus alone.
- Tests: the Connect view's drag helper scrolls the row into view first, as a person would; the 1,440 fit test checks the window's width only when its screen can hold 1,440 (the minimum size is checked everywhere).
- Added after the first CI run (Gate run 49622937534 on eadb0f1, Dec 15): macOS and Linux were green; Windows showed what the crash had hidden.
  - `scripts/measure_scale.py`: Windows has no `os.wait4`, so there the report gives seconds and leaves peak memory empty instead of failing.
  - `.github/workflows/gate.yml`: the headless job leaves out the `benchmark` tests, as `scripts/check.sh` and the marker's own description already do; it was running the 5M-row measurements in CI.
  - `tests/gui/conftest.py`: Qt's notice that Windows fitted a window to the CI runner's 1,024-pixel screen is not a defect, so it no longer fails a GUI test (15 tests).
  - `tests/gui/test_polish_two.py`: on Windows PySide6 reads a popup's flags back without the two highest bits (the full-screen button hint Qt always adds is missing from the read too), so the no-shadow flag is checked off Windows only.

## Out of scope

- Packaged smoke tests on Windows and macOS (INT-049).

## Constraints

- No new library. No change to what a page shows.
- Tests that must not change: everything but the two test helpers named above.

## Decisions made before starting

- Tab reaching every control on macOS is the accessibility requirement (GUI-05, NFR accessibility), so the app sets it rather than following the macOS keyboard-navigation setting.

## Open questions

- None.

## Files that change

- src/dataloaderpp/engines/parquet_import.py
- src/dataloaderpp/infrastructure/system_memory.py
- src/dataloaderpp/ui/theme.py
- tests/unit/test_parquet_engine.py
- tests/gui/test_platform_focus.py
- tests/gui/test_mapping_connect.py
- tests/gui/test_ui_polish.py
- tests/gui/conftest.py
- tests/gui/test_polish_two.py
- scripts/measure_scale.py
- tests/unit/test_measure_scale.py
- .github/workflows/gate.yml
- docs/intents/INT-067-windows-and-mac-gate-fixes/**
- docs/intents/BACKLOG.md
- docs/delivery/*
- docs/planning/build-order-v0.6.md
- docs/ARCHITECTURE.md
- docs/TEST_PLAN.md
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md

## Departures

- Four more fixes after the first CI run, in this intent rather than a new one, as planned ("any further failure it shows is fixed under this intent").

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_parquet_engine.py | a 1,200-column file imports; the text size of a 1,200-column file is still counted | `ParquetInvalidError` (expression depth over 1,000) |
| tests/gui/test_platform_focus.py | with macOS's text-only tabbing, the app tabs to every control; a drop-down with Tab focus alone is reachable | the behavior stays text-only; the drop-down keeps Tab focus alone |
| tests/gui/test_mapping_connect.py | a field below the fold takes a drag | the drop lands outside the list and links nothing |

## Done when

- [x] A Parquet file of more than 1,000 columns imports, and its text size is still checked
- [x] mypy is clean for Linux, Windows and macOS (`mypy --platform win32` and `darwin` run locally)
- [x] With macOS's tabbing defaults, Tab reaches every drop-down
- [x] The Connect view's drag test and the 1,440 fit test hold on a smaller screen
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`; the first CI run's Windows failures are listed in `evidence/gates.md`
- [x] Gate green on Windows x64 and macOS arm64 in CI (needs a push, then a dispatched run): Gate run 49629079689 on 19b96a9, Dec 15, every job green on Linux, Windows and macOS
