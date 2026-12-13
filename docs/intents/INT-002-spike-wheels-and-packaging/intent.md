# INT-002: Spike: wheels and packaging

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** STD-01, §17, CLI-16, [S29]
- **ADRs touched:** ADR-0019 (PyInstaller details recorded); a new ADR only if the spike finds a gap
- **Size:** one day part-time
- **Status:** done
- **Mockup:** none

## Why

Before any app code depends on them, prove that the stack installs and bundles on the two targets: PySide6, Polars, DuckDB and keyring on Python 3.14, and one PyInstaller folder that holds both the windowed app and a console `dlpp` that can print to a terminal. A bad answer here changes STD-01 or the packaging tool, so it is cheapest now.

## Scope

- `spikes/int002/probe_wheels.py`: imports PySide6, Polars, DuckDB and keyring, runs one small call on each (Qt version, a Polars sum, a DuckDB `select 42`, the keyring backend name, no secret written) and prints a JSON report; exit 1 if any import or call fails.
- `spikes/int002/hello_window.py`: the smallest PySide6 Widgets window; `--smoke --marker PATH` writes a line to `PATH` and quits at once.
- `spikes/int002/dlpp_console.py`: console entry that runs the real `dataloaderpp.cli.main.run`.
- `spikes/int002/dataloaderpp.spec`: one PyInstaller spec with two executables in one folder, the windowed `DataLoaderPP` and the console `dlpp`; on macOS a `.app` that holds both in `Contents/MacOS`.
- `spikes/int002/smoke_bundle.py`: finds both executables in the built folder, runs `dlpp` and checks its output, runs the window with `--smoke` offscreen and checks the marker, and on Windows reads each executable's PE subsystem (console 3, windowed 2); prints a JSON report with the folder size.
- `.github/workflows/spike-packaging.yml`: `windows-latest` and `macos-latest`, run by hand or on a push that touches `spikes/` or the workflow; uploads the two reports.
- `pyproject.toml` and `uv.lock`: a `spike` dependency group (PyInstaller, Polars, DuckDB, keyring).

## Out of scope

- Real dependencies in `[project.dependencies]`: Polars, DuckDB and keyring join when the intents that use them start (INT-005 onward).
- Signing and notarizing either executable: no certificates yet (SPEC §17, before 1.0); stays TBC.
- The Windows installer, the `bin` folder on the PATH and the macOS "Install command-line tool" action (INT-046).
- The packaged smoke test on a real display (GUI-07, INT-049).

## Constraints

- Nothing runs on Venkat's machines; Windows and macOS proof comes from GitHub Actions runners.
- No network in unit tests; the spike job may download wheels only through `uv` with the lockfile.
- The spike code stays out of `src/`, so import-linter and the headless job are unaffected; ruff still checks it.
- Unit tests must not import PySide6, Polars, DuckDB or keyring, so the headless job runs them without the extras.
- Tests that must not change: all of INT-001's. Assertions that may change, and why: none.

## Decisions made before starting

- Proof runs in GitHub Actions on `windows-latest` and `macos-latest`, the same runners as the gate (Venkat's "Push", Dec 13, 2026, answers the build order's "GitHub CI or a local script" question).
- PyInstaller is the packaging tool named in SPEC §17 and ADR-0019; one-folder mode only.
- The window is started with `QT_QPA_PLATFORM=offscreen` in CI, because a runner has no reliable display; the real-display run is GUI-07.
- DEC-02 (Python version) and DEC-03 (Qt modules and bundling) are Venkat's: the spike reports evidence and raises them; it does not decide them.
- Made while building (Dec 13, 2026), for review:
  - A `spike` dependency group carries PyInstaller, Polars, DuckDB and keyring, so nothing reaches `[project] dependencies` early.
  - The probe reads a version from package metadata when a module has no `__version__` (keyring).
  - DuckDB 2.0 has no `Relation.fetchone()`; later intents use `fetchall()` or a cursor (recorded in `evidence/spike.md`).

## Open questions

- None.

## Files that change

- pyproject.toml
- uv.lock
- spikes/int002/*
- tests/unit/_spike.py
- tests/unit/test_spike_probe_wheels.py
- tests/unit/test_spike_smoke_bundle.py
- tests/unit/test_spike_spec.py
- .github/workflows/spike-packaging.yml

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_spike_probe_wheels.py` | With fake modules, the report lists each package's version and the call result; a missing package is reported and the exit code is 1 | Probe missing |
| `tests/unit/test_spike_smoke_bundle.py` | The PE reader returns 3 for a console header and 2 for a windowed one; executables are found for the Windows folder and the macOS `.app` layout; a `dlpp` output without the not-built line fails | Smoke script missing |
| `tests/unit/test_spike_spec.py` | The spec defines exactly two executables, `DataLoaderPP` windowed and `dlpp` console, collected into one folder | Spec missing |

## Done when

- [x] The spike job is green on Windows x64 and macOS arm64, and the evidence note records each package's version on Python 3.14 for both
- [x] One folder holds both executables on each target; `dlpp` prints the not-built line to its output on Windows and macOS; the window starts and quits on each; folder sizes recorded
- [x] Any gap has an ADR and a SUPPORT_MATRIX update; ADR-0019 and SUPPORT_MATRIX record what the spike settled and what stays TBC
- [x] DEC-02 and DEC-03 are answered by Venkat or raised to him with the evidence
- [x] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
