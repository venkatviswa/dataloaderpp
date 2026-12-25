# INT-050: Offline CLI commands

- **Release:** 0.2.0 (offline-studio)
- **SPEC IDs:** CLI-02 (offline commands: import, profile, run a recipe to a new artifact, validate a recipe file, diff two artifacts, export), CLI-07 (`--json` and exit codes), CLI-08 (no record values on stdout or stderr), CLI-15 (`dlpp validate <file>`), AC-32 (offline part: the same scenario passes through the services and the CLI)
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs. Split from INT-019 on Dec 13. It adds the diff modules and six command files; kept as one intent because the commands share one parity suite.
- **Status:** done
- **Mockup:** none

## Why

Every offline step built so far (import, profile, recipes, export) is reachable only from Python. These commands let Venkat, a script or a CI job run the whole offline flow from a terminal, see what changed between two tables, and check a recipe file before using it.

## Scope

- Every data command names its scope like `dlpp workspace`: `--workspace` (ID or exact name) with exactly one of `--client` and `--unassigned`. The scope check moves from `cli/commands/workspaces.py` to `cli/commands/_shared.py` so both use it.
- `dlpp import <file>`: CSV into a workspace, with `--delimiter`, `--quote`, `--encoding`, `--no-header` and `--skip-malformed`. Prints the dataset and table IDs, rows, column names and rejected line numbers with reasons. An `.xlsx`, `.xlsm` or `.xls` file is refused as a usage error until INT-010.
- `dlpp profile <table>`: profiles a table (`--sample-rows`). Prints the stored profile's ID, row and duplicate-row counts, the method, and for each column its inferred type and share, nulls, blanks, distinct, duplicates and string lengths.
- `dlpp recipe run <recipe-file> <table>`: runs a recipe file on a table (`--dry-run`, `--allow-skip`). Prints the new table's ID, each quarantine's ID with its step, rows in and out, and each step's counts.
- `dlpp validate <file>`: checks a recipe file against its contract, with no workspace. `--kind recipe` is the default and the only kind in 0.2.0; mappings, policies and load settings add their kinds in their own intents. A valid file prints the recipe ID, step count and canonical hash; an invalid one exits 1 and prints each problem's location and type.
- `dlpp diff <table-a> <table-b>`: compares two tables of one workspace, matching rows by the lineage column. Prints rows in each, rows matched, added and removed, columns added, removed and retyped, and changed-cell counts by shared column (compared in text form, null equal to null).
- `dlpp export <table> <file>`: the INT-019 export (`--format`, default from the file name; `--overwrite`). Prints the file and manifest paths, rows, columns and how many were left out; in text mode the unmasked warning goes to stderr.
- New `core/diffs.py`: `TableDiff`, `ColumnChange`, the `DiffStore` port and errors `diff_not_a_table` and `diff_lineage`.
- New `engines/diff.py`: `diff_tables(a, b) -> TableDiff` with Polars.
- New `application/diffs/`: `DiffService.compare` reads both tables through the workspace service (checksums checked), stores nothing and logs `diff.compared` with IDs and counts.
- New `core/validation.py`: `FileKind`, `FileCheck` and `check_file(raw, kind)`.
- `bootstrap.py`: `offline_services(environ)` opens one registry and yields every offline service; `diff_service` like the others.
- `cli/exit_codes.py`: the two diff codes refuse (3).

## Out of scope

- XLSX import: INT-010.
- Listing a workspace's artifacts from the CLI: backlog; the IDs come from each command's output for now.
- Saving recipes into a workspace from the CLI (`dlpp recipe save`): backlog; `recipe run` reads the file each time.
- Profile values (top values, numeric summaries, date ranges) on stdout: CLI-08 keeps record values off stdout, so the CLI shows counts only; the stored profile artifact keeps what the service computed.
- `dlpp sql` (CLI-10): V1 0.7.0 (0.6.0 before the Dec 25 release order).

## Constraints

- No new libraries.
- stdout and stderr carry IDs, counts, column names, hashes, problem locations and the paths the user typed, never a record value, a fill or map value, or a recipe step's parameters (CLI-08).
- A recipe file is read up to 1 MiB plus one byte, so a huge file is refused without reading it all.
- The same scenario through the services and through the CLI gives byte-identical tables and exports (AC-32 offline).
- Tests that must not change: all existing. `tests/unit/test_cli_workspaces.py` keeps its cases while the scope check moves.

## Decisions made before starting

- Rows are matched by the lineage column, so a diff after a recipe tells changed rows from added and removed ones; a table without unique lineage is refused with `diff_lineage`.
- A cell counts as changed when its text form differs (null equals null), the same rule as `cells_changed` in INT-015, so a cast that keeps the text is not a change.
- `dlpp validate` exits 1 (findings) for an invalid file, and 3 for a file over 1 MiB, as `recipe_too_large` already does.
- `--allow-skip` is the CLI form of INT-016's explicit skip authorization; without it a recipe with a `skip` step exits 14.
- The data commands need a scope every time: there is no remembered active client in 0.2.0 (as in INT-047).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/diffs.py
- src/dataloaderpp/core/validation.py
- src/dataloaderpp/engines/diff.py
- src/dataloaderpp/application/diffs/__init__.py
- src/dataloaderpp/application/diffs/service.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/output.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/cli/commands/_shared.py
- src/dataloaderpp/cli/commands/workspaces.py
- src/dataloaderpp/cli/commands/imports.py
- src/dataloaderpp/cli/commands/profiles.py
- src/dataloaderpp/cli/commands/recipes.py
- src/dataloaderpp/cli/commands/validate.py
- src/dataloaderpp/cli/commands/diffs.py
- src/dataloaderpp/cli/commands/exports.py
- tests/unit/test_core_diffs.py
- tests/unit/test_core_validation.py
- tests/unit/test_diff_engine.py
- tests/unit/test_diff_service.py
- tests/unit/test_cli_offline.py
- tests/unit/test_cli_parity.py
- tests/security/test_cli_offline_output_has_no_values.py

## Departures

- `src/dataloaderpp/cli/output.py` changed: `emit_findings` for exit 1 results and `plural` for text counts.
- `tests/unit/test_cli_offline.py` gained two cases after the code: singular and plural text, and bad CSV options and an unknown export name as usage errors.
- Archived workspaces can be diffed: the diff stores nothing, so it needs no active workspace.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_diffs.py | Diff contracts validate; counts add up; errors hold no values | ImportError |
| tests/unit/test_core_validation.py | A valid recipe gives its ID, step count and hash; bad JSON, a missing field and a bad step give locations and types and no values; over 1 MiB refused | ImportError |
| tests/unit/test_diff_engine.py | Identical tables; changed cells by column; added and removed rows; added, removed and retyped columns; null equals null; a text-preserving cast is no change; missing or repeated lineage refused; order of rows ignored | ImportError |
| tests/unit/test_diff_service.py | Compares two tables, stores nothing, logs IDs and counts; refuses non-tables and other scopes; checksum checked | ImportError |
| tests/unit/test_cli_offline.py | Each command in text and `--json`; scope required; XLSX refused; validate exit 1 and 3; skip needs `--allow-skip` (exit 14); dry run stores nothing; export refuses an existing file without `--overwrite` | exit 2: no such command |
| tests/unit/test_cli_parity.py | Import, recipe run and export through the services and through the CLI give the same table and export bytes; diff and profile counts match | exit 2 |
| tests/security/test_cli_offline_output_has_no_values.py | Planted values, fill and map values absent from stdout, stderr and logs of every command, text and JSON | exit 2 |

## Done when

- [x] `dlpp import`, `profile`, `recipe run`, `validate`, `diff` and `export` work offline in text and `--json`, with the documented exit codes.
- [x] The parity suite gives identical bytes through the services and the CLI.
- [x] Full gate green (`bash scripts/check.sh`) locally, every gate but the dependency audit. Linux CI is owed: GitHub Actions stopped starting jobs, and Venkat chose on Dec 13 to keep building on local checks (docs/delivery/ci-owed.md).
