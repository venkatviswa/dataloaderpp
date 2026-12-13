# INT-011: Profiling engine

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** EXP-03, EXP-04, EXP-05 (labels only), EXP-06, §6, §14 (dataset scale), ENC-06
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the engine and service, one for the docs
- **Status:** done
- **Mockup:** none

## Why

The grid and profile view that shows this is INT-014.

After an import the first question is "what is in this file?". This answers it per column: how many rows, blanks and nulls, what type the text looks like, how many distinct values and duplicates, number and date ranges, and which columns look empty, constant, mixed or like an ID, with every figure marked exact or sampled.

## Scope

- `src/dataloaderpp/core/profiling.py`: frozen `ProfileOptions` (sample size, default none meaning exact; top values per column, default 10; include values, default off; high-cardinality ratio, default 0.9), `InferredType` (empty, boolean, integer, decimal, date, datetime, text), `ColumnFlag` (all null, constant, high cardinality, mixed format, candidate ID), `Method` (exact, or sampled with the sample size), `NumericSummary` (min, max, mean, standard deviation, 25th, 50th and 75th percentiles), `ColumnProfile`, `DatasetProfile` (rows, duplicate rows, columns, method), the `ProfileStore` port and typed errors.
- `src/dataloaderpp/engines/profiling.py`: `profile_table(connection, table, options)` profiles a Parquet table from INT-009 in the workspace's locked DuckDB. Row, null and blank counts are always exact. Types are inferred from the text: the narrowest type that every non-blank value casts to; a column whose best type covers at least half but not all values is flagged mixed format. Distinct and duplicate counts, string lengths, numeric summaries, date ranges and top values are exact, or computed on a repeatable reservoir sample when a sample size is set and the table is larger, and labelled with the method and sample size. The lineage column `__dlpp_row` is left out.
- `src/dataloaderpp/application/profiling/`: `ProfileService.profile(workspace_id, artifact_id, options, *, active_client)`: active workspace of the active client; profiles a table artifact; stores the profile as a `DERIVED_RESTRICTED` JSON artifact whose parent is the table, step version `profile/1`; logs IDs and counts only.
- `scripts/measure_profile.py` and `.github/workflows/performance.yml`: builds a synthetic 1M-row, 30-column mixed-type table, profiles it and records wall time and peak process memory on Windows and macOS runners; the result goes in `evidence/`.
- `src/dataloaderpp/bootstrap.py`, `src/dataloaderpp/cli/exit_codes.py`: wiring and the new error codes.

## Out of scope

- Charts and drill-down to affected rows (EXP-05 screens): INT-013 and INT-014. This intent gives the counts and labels they show.
- `dlpp profile` on the command line: INT-019.
- Outliers, correlations, drift and dataset comparison (EXP-07, EXP-08): V1.
- Approximate distinct counts (HyperLogLog): exact counts are fast enough at 1M rows; revisit if the measurement says otherwise.
- Casting columns to a type: INT-015. Profiling only reports what the text looks like.

## Constraints

- `core` stays standard library and Pydantic; only `engines` imports DuckDB for profiling; `application` reaches files through ports (import-linter).
- A profile can hold record values (top values, text minimum and maximum). With include values off, which is the default, it holds counts, lengths and numeric aggregates only (§6: "default reports show redacted or aggregate data"). Either way it lives only as an artifact inside the workspace: never in `state.sqlite`, a log line or an error message (ENC-06). A security test checks both.
- Every sampled figure carries its method and sample size; row, null and blank counts are never sampled (§14 processing correctness).
- Same table and options give the same profile (repeatable sample seed).
- Synthetic data only.
- Tests that must not change: everything already built. Assertions that may change, and why: none expected.

## Decisions made before starting

- Profile on the parsed table artifact from INT-009, not the source file.
- Candidate ID: no nulls or blanks and every value distinct; or every value looks like a 15- or 18-character Salesforce ID.
- High cardinality: a text column, not a candidate ID, whose distinct share of non-blank values is at or above the ratio.
- The 1M-row run is a measurement, not a pass or fail gate; the result is recorded against the §14 target (peak RAM at most 4 GB).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/profiling.py
- src/dataloaderpp/engines/*
- src/dataloaderpp/application/profiling/*
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- scripts/measure_profile.py
- .github/workflows/performance.yml
- tests/unit/test_core_profiling.py
- tests/unit/test_profiling_engine.py
- tests/unit/test_profile_service.py
- tests/unit/test_measure_profile.py
- tests/unit/test_cli_exit_codes.py
- tests/security/test_profile_holds_no_values.py
- BUILD_STATUS.md

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_profiling.py | Option defaults and bounds; a sampled method needs a sample size; every profiling error has a code | No module `core.profiling` |
| tests/unit/test_profiling_engine.py | Exact counts of rows, nulls and blanks; type inference for each type; mixed format; distinct and duplicate counts; numeric summary and date range; string lengths; top values only with include values on; each flag; sampled labels on a larger table and exact counts kept; same result twice; lineage column left out | No module `engines.profiling` |
| tests/unit/test_profile_service.py | Profile stored as `DERIVED_RESTRICTED` with the table as parent; a source artifact refused; another client's workspace refused; logs carry IDs and counts only; bootstrap wiring | No module `application.profiling` |
| tests/unit/test_measure_profile.py | The script builds a small table, profiles it and writes a report with rows, columns, seconds and peak memory only | No file `scripts/measure_profile.py` |
| tests/security/test_profile_holds_no_values.py | With include values off, planted values are absent from the stored profile; with either setting, absent from `state.sqlite` and logs | No module `application.profiling` |

## Done when

- [x] Every non-lineage column gets counts, an inferred type, distinct and duplicate counts, lengths, numeric or date summaries where they apply, and flags
- [x] Exact and sampled figures are labelled; row, null and blank counts always exact
- [x] The profile is stored as a `DERIVED_RESTRICTED` artifact; without include values it holds no record value
- [x] 1M rows by 30 columns profiled on the Windows and macOS runners, wall time and peak memory recorded against the §14 target
- [x] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
