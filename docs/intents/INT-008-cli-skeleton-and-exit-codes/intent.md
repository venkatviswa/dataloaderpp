# INT-008: CLI skeleton and exit codes

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** CLI-01, CLI-07, CLI-08, STO-02, STO-03, STO-04, ADR-0017
- **ADRs touched:** ADR-0020 (new: CLI library and exit codes), ADR-0017 (license TBCs settled)
- **Size:** two days part-time, in two commits: (1) Typer CLI and exit codes, (2) preferences
- **Status:** in progress
- **Mockup:** none

## Why

The CLI is the first client and the test harness for every later service, and scripts and CI jobs will depend on its exit codes and `--json` output from the first command. Preferences and their precedence have to exist before the CLI and the desktop shell both read them (moved here from INT-012 in build order v0.6).

## Scope

Part 1, Typer CLI:

- `src/dataloaderpp/cli/exit_codes.py`: `ExitCode`, the table from ADR-0020, and `exit_code_for(error)`, the one place an error becomes an exit code.
- `src/dataloaderpp/cli/output.py`: text and `--json` rendering of a result or an error, one JSON document per run (`ok`, `exit_code`, `result` or `error` and `message`).
- `src/dataloaderpp/cli/main.py`: the Typer app with the global `--version` and `--json` options; `main(argv)` sets up redacted logging to stderr, refuses any argument that looks like a secret without echoing it, runs the app and maps every outcome to an exit code (usage error 2, unexpected exception 4 with no traceback or exception text). `dlpp` with no command keeps the 0.1.0 not-built line.
- `docs/adr/0020-cli-library-and-exit-codes.md`.

Part 2, preferences:

- `src/dataloaderpp/core/preferences.py`: the versioned `Preferences` model (allowlisted keys only, unknown keys rejected) and `resolve_setting`, the STO-04 precedence.
- `src/dataloaderpp/infrastructure/preferences/`: load with `tomllib`, atomic save with `tomli-w`, a corrupt file renamed with `.bak` and a timestamp, reset, and the location from `platformdirs` under `DLPP_DATA_DIR` when set.
- `src/dataloaderpp/bootstrap.py`: the composition root, which builds the preferences store for the CLI.
- `pyproject.toml` and `uv.lock`: Typer, tomli-w and platformdirs join `[project] dependencies`.
- Tests: `tests/unit/test_cli_*.py`, `tests/unit/test_core_preferences.py`, `tests/unit/test_preferences_store.py`, `tests/security/test_no_secret_arguments.py`.

## Out of scope

- Every real command: setup commands in INT-047, offline commands from INT-010, plan and run in INT-045.
- The AC-38 scan after a two-client session: lands with the first two-client test in INT-047 (build order v0.6); this intent scans a file written with every preference set.
- Client policies that a preference could try to loosen: they arrive with the registry (INT-006); this intent keeps every safety setting out of the preferences schema.
- Settings and Reset preferences in the desktop shell: INT-012, over the same store.

## Constraints

- `cli` imports `core`, `application` and the composition root only; never PySide6 or `ui` (import-linter, headless CI job).
- No secret on stdout, stderr or in arguments (CLI-08): errors print their author-written message only, the redacting logger from INT-005 handles logs.
- Tests never write to the real data folder (the session guard sets `DLPP_DATA_DIR` and `HOME`).
- Tests that must not change: all of INT-001's, INT-002's, INT-003's and INT-005's. Assertions that may change, and why: none; `dlpp` with no command keeps the not-built line, so INT-001's stub test and INT-002's bundle smoke still hold.

## Decisions made before starting

- Typer is the CLI library (Venkat, Dec 13, 2026, "Use Typer"); Click and Rich come with it.
- Exit codes keep Profile A's 0 to 4 and add the distinct outcomes CLI-07 names, in an ADR because they extend the profile's table.
- Licenses checked from package metadata on Dec 13, 2026: Typer MIT, Click BSD-3-Clause, Rich MIT, shellingham ISC, annotated-doc MIT, tomli-w MIT, platformdirs MIT. All permit Apache-2.0 distribution, which settles ADR-0017's two TBCs.
- One intent in two commits rather than INT-008a and 008b, because ain-kit intent IDs are numbers only.

## Open questions

- None.

## Files that change

- pyproject.toml
- uv.lock
- src/dataloaderpp/cli/*
- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/infrastructure/preferences/*
- src/dataloaderpp/bootstrap.py
- tests/unit/test_cli_*.py
- tests/unit/test_core_preferences.py
- tests/unit/test_preferences_store.py
- tests/security/test_no_secret_arguments.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_cli_exit_codes.py` | Table values are fixed; every `DataLoaderError` class in `core.errors` has a code; an unknown error is internal | Module missing |
| `tests/unit/test_cli_main.py` | `--version` text and JSON; no command keeps the not-built line; unknown option exits 2 in text and JSON; a typed error exits with its code and message; an unexpected exception exits 4 with no exception text; the installed `dlpp` runs in a subprocess | Options and mapping missing |
| `tests/security/test_no_secret_arguments.py` | No option or argument in the command tree is named like a secret; an argument that looks like a secret is refused with exit 2 and never echoed | Guard missing |
| `tests/unit/test_core_preferences.py` | Defaults; unknown keys and bad values refused; schema holds no safety setting and no free-text field; precedence option, then `DLPP_*` variable, then file, then default | Module missing |
| `tests/unit/test_preferences_store.py` | Round trip; atomic write leaves no temp file; corrupt or invalid file renamed `.bak` with a message and defaults loaded; reset deletes only the preferences file; the written file holds none of the planted values | Module missing |

## Done when

- [ ] `dlpp --version` and `dlpp --version --json` work, and every exit code in ADR-0020 is covered by a test
- [ ] No argument can carry a secret: the name check and the runtime refusal both pass
- [ ] `preferences.toml` loads, saves atomically, survives a corrupt file and resets alone; precedence follows STO-04
- [ ] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
