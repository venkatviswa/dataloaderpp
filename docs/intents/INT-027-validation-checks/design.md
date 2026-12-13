# INT-027 design

## Problem

Every mapped value has to be tested against its field before a load: type, length, precision, picklist, key and record type rules. Tables can be large, the checks must not keep values anywhere but the workspace table, and the answer must be the same on every run.

## Options considered

| Option | For | Against |
|---|---|---|
| Loop over rows in Python and test each value | Simple to read | Slow on large tables; easy to leak a value into an error message |
| Polars expressions, one mask per field and check, over text columns | Fast, column at a time; a mask yields only row numbers | Picklist rules that depend on record type and controller are awkward as expressions |
| Polars masks, plus picklist rules tested once per distinct value combination in Python and joined back | Fast and exact; Python code sees each distinct value once | Two code paths |

## Chosen approach

The third. Each mapped entry becomes one text column, read the way the export writes it: text as is, dates `YYYY-MM-DD`, zoned date-times in UTC with `Z`, checkboxes `true`/`false`, numbers as written; a naive date-time column stays without a zone so it is flagged. Constants become a column of the same value. A row's record type column is worked out once. Each check is a mask; only `(row, field, code)` leaves it. Picklist, multi-select, record type and dependent picklist rules are tested once per distinct `(record type, [controller,] value)` and the failing combinations joined back to rows. Findings are deduplicated and sorted by row, field and code; counts by readiness, code and field.

## Interfaces

- `core.preflight`: `ROW_CHECKS`, `RowState`, `PreflightOptions`, `CheckCount`, `PreflightReport`, `PreflightTableError`, `combined_readiness(mapping, counts)`, `row_state(readinesses)`.
- `engines.preflight.run_preflight(table, mapping, describe, options=None, *, diagnostics, ready) -> PreflightReport`: writes the diagnostics Parquet (`__dlpp_row`, `field`, `code`, written even when empty) and the ready Parquet (rows with no blocking finding, all columns, payload marks kept).

## Risks and how the tests cover them

- A value leaking: `tests/security/test_preflight_keeps_no_values.py` plants values in every checked column and a constant and searches the report, logs and diagnostics.
- Wrong row blocked or passed: one test per code with a clean neighbour row, plus blanks, constants, typed columns and record-type cases in `tests/unit/test_preflight_engine.py`.
- Non-deterministic output: `test_diagnostics_are_sorted_and_repeatable` runs twice and compares files.
