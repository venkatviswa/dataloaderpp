# INT-050 design

## Problem

The offline services exist but only Python can call them. CLI-02 asks for six commands that a person, a script or a CI job can run, with `--json`, the ADR-0020 exit codes and nothing from the records on the terminal. One of them, diff, has no service yet.

## Options considered

| Question | Options | Chosen |
|---|---|---|
| How a command finds its services | One bootstrap factory per service, opened side by side; one context that opens the registry once and builds them all | One context, `offline_services`, so a command holds one registry connection and the parity suite uses the same wiring |
| How a diff matches rows | By position; by a key column the user names; by the lineage column | Lineage: every table keeps it through every step, so changed rows are told from added and removed ones without asking |
| What counts as a changed cell | Typed comparison; text-form comparison | Text form, null equal to null: the INT-015 `cells_changed` rule, so the diff and the step counts agree |
| How `validate` reports problems | Exit 3 like other refusals; exit 1 with the problems | Exit 1 (ADR-0020 "it ran and found problems"), with one JSON document that has `ok` false, `error` `findings` and the result |
| What `profile` prints | Everything the service stored; counts only | Counts, types and lengths: top values, numeric summaries and date ranges are record values (CLI-08) |

## Chosen approach

`cli/commands/_shared.py` gains the scope options, `scope_of` (moved from `workspaces.py`), the `offline` context manager that yields the services, the workspace and its client ID, and `read_limited`. Each command is a thin function: parse options, call one service, shape a result dictionary and its text from the same values, and let `main` turn any typed error into its exit code. Recipe files are read through `read_limited` so a file over 1 MiB is refused before it is read whole.

`engines/diff.py` reads both Parquet files with Polars, checks that lineage is present, unique and never null, renames the shared columns to positional names on each side (so no user column can meet a join suffix), joins on lineage and counts `ne_missing` per column after a cast to text. `application/diffs` copies both artifacts into `tmp/`, runs the engine, removes the copies and logs counts.

`core/validation.py` wraps `parse_recipe`: a `ContractError` becomes `FileCheck(valid=False, problems=...)`; a valid recipe returns its ID, step count and canonical hash. `FileKind` has one member so later kinds are additive.

## Interfaces

- `core.diffs`: `ColumnChange`, `TableDiff` (`cells_changed_total`, `identical`), `DiffStore`, `DiffNotATableError`, `DiffLineageError`.
- `engines.diff.diff_tables(first, second) -> TableDiff`.
- `application.diffs.DiffService.compare(workspace_id, first_id, second_id, *, active_client) -> TableDiff`.
- `core.validation`: `FileKind`, `FileCheck`, `check_file(raw, kind=FileKind.RECIPE)`.
- `bootstrap.OfflineServices`, `offline_services(environ)`, `diff_service(environ)`.
- `cli.output.emit_findings`, `cli.output.plural`.
- Commands: `dlpp import`, `dlpp profile`, `dlpp recipe run`, `dlpp validate`, `dlpp diff`, `dlpp export`.

## Risks and how the tests cover them

- A value reaches the terminal through an error, a step echo or a profile: `tests/security/test_cli_offline_output_has_no_values.py` runs every command, a blocked run and an invalid file, in text and JSON, with planted record, fill, map and pattern values.
- The CLI drifts from the services: `tests/unit/test_cli_parity.py` runs import, profile, a six-step recipe with a quarantine and dedup, diff and export both ways and compares bytes and counts.
- A diff miscounts after reordering or column renames: `tests/unit/test_diff_engine.py` covers order, added and removed rows and columns, retyped columns, text-preserving casts and a column named like a join suffix.
