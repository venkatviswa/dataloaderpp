# INT-130: Save a job's successes and failures as files

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §11.3 (results and reconciliation), §11.4 (retry), AC-12, EXP-01
- **ADRs touched:** none expected
- **Size:** one or two days part-time; split into a (service and CLI) and b (Jobs page) if it grows
- **Status:** done Dec 20, 2026 (added Dec 20 from Venkat: "Add it to 0.4.0", after his question on 80k successes and 20k failures; boards 29 and 30 approved: "Looks good. Let's build")
- **Mockup:** boards 29 (Jobs page buttons) and 30 (save window, Saved strip, `dlpp job export`) on canvas page p10 "Save results (Dec 20)"

## Why

After a load of 100,000 rows where 80,000 succeed and 20,000 fail, people need two files: the failures, to fix in the system the data came from, and the successes with the record IDs Salesforce made, to write back there. Today the app keeps Salesforce's result files and offers a retry table, but has no way to save either list as a file.

## Scope

- `application/jobs/export.py` (new) `ResultExport` service: builds a successes file and a failures file for one job, a split plan's parts joined into one file, from the result files the workspace already keeps (INT-038, INT-119, INT-122). No call to Salesforce.
  - Successes file: input row number, new record ID (`sf__Id`), created flag (`sf__Created`), in input row order.
  - Failures file: input row number, the row's original columns as sent, error code and error message (split from `sf__Error`), in input row order. Unprocessed rows go in with error code `UNPROCESSED`.
- Formats: CSV (UTF-8, comma) and Excel (`.xlsx`, through openpyxl, already an app dependency).
- `cli/commands/jobs.py`: `dlpp job export JOB --workspace W --client C --kind successes|failures --out FILE [--format csv|xlsx]`. It prints counts and the path, never a value (CLI-08).
- `ui/jobs_page.py`, `ui/jobs_view.py`: Save successes… and Save failures… buttons on the Jobs page, each opening a save dialog (CSV or Excel), off while a job runs or has no results.
- `docs/CLI_GUIDE.md` (and the bundled copy), README Jobs section.

## Out of scope

- Writing the IDs back to the source system (the user does that with the file).
- Saving results for REST jobs past what the journal keeps (same service, but only Bulk results are tested here unless REST results turn out to share the path).
- Spreadsheet formula guard on these files (BACKLOG row "Spreadsheet formula guard for CSV exports").

## Constraints

- Privacy: both files hold record values, so they are written only where the user picks (save dialog or `--out`), never into state.sqlite, the log or CLI output. No new state column. The save is logged with counts and the file kind only.
- Streams row by row from the kept result files: a 100,000 row job with 300 columns saves in flat memory (same test pattern as INT-122).
- Refuses a running job, a job with no kept results, and an archived workspace, each with a plain reason.
- An existing file at `--out` is not replaced without `--force` (CLI) or the save dialog's own replace prompt (GUI).
- Tests that must not change: everything under `tests/security/`. Assertions that may change: none expected.

## Decisions made before starting

- Number: INT-125 is taken by the 0.5.0 lock-friendly order intent, so this takes the next free number, INT-130, and sits in the 0.4.0 table right after INT-124.
- The input row number is the row's lineage number (`__dlpp_row`), which reconciliation already uses to join result rows to the plan's rows.
- Error code and message come from splitting `sf__Error` at the first `:` (Salesforce writes `CODE:message`); a value with no code goes in whole as the message.
- Built after INT-124 so the Jobs page work is done once.

## Open questions

- [x] Board for the Jobs page buttons: boards 29 and 30, approved Dec 20 ("Looks good. Let's build").

## Files that change

- src/dataloaderpp/core/result_export.py (new)
- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/engines/result_export.py (new)
- src/dataloaderpp/application/jobs/export.py (new)
- src/dataloaderpp/application/jobs/reconcile.py
- src/dataloaderpp/application/jobs/__init__.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/commands/jobs.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- src/dataloaderpp/ui/help/FEATURES.md
- docs/CLI_GUIDE.md
- docs/FEATURES.md
- README.md
- tests/unit/test_result_export.py (new)
- tests/unit/test_cli_jobs.py
- tests/unit/test_cli_bulk_errors.py
- tests/gui/test_jobs_page.py
- tests/security/test_result_export_no_values.py (new)

## Departures

- Rows are matched through the job's reconciliation, not by reading Salesforce's result files again: `ReconcileService` fills an optional `ResultDetail` (created flag and messages per row), so a Bulk job's results are matched to rows by key exactly as the Errors and Records tabs show them. The input row number is still the lineage number.
- The error message drops Salesforce's trailing field list as well as the code (`REQUIRED_FIELD_MISSING:Required fields are missing: [Phone]:Phone --` gives `Required fields are missing: [Phone]`). Rolled back rows go in the failures file with their own codes, or `ROLLED_BACK` when there are none. Rows whose outcome is unknown are left out of both files and counted, as the retry table does.
- The core contracts and the writer are their own modules (`core/result_export.py`, `engines/result_export.py`) so the service stays Qt-free and Polars stays in engines.
- `dlpp job export` takes `--overwrite` as another name for `--force`, and its refusals exit 3 (refused) like the other job commands.
- The system save window can't show the board's line about which columns each file holds, so that line is the button's tooltip, with the row count.
- The "New" tag on board 29 was read as a review cue for the board, not built.
- Create retry table's note moved below the buttons, so the four buttons sit in one row as drawn.
- The no-results reason also covers result files deleted from this computer after the job ended.
- CSV values are written as they are (the formula guard stays in the backlog); in Excel every value is written as text, so a value starting with = never runs as a formula.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_result_export.py | successes file has input row, ID, created flag in row order; split plan joins parts | ImportError: no `export` module |
| tests/unit/test_result_export.py | failures file has input row, original columns, code and message; unprocessed rows marked | ImportError |
| tests/unit/test_result_export.py | CSV and Excel give the same rows; 100,000 × 300 saves under a memory ceiling | ImportError |
| tests/unit/test_result_export.py | running job, no results, archived workspace, existing file each refused | ImportError |
| tests/unit/test_cli_jobs.py | `dlpp job export` writes the file and prints counts only | No such command: export |
| tests/security/test_result_export_no_values.py | no value in state, log or CLI output after a save | ImportError |
| tests/gui/test_jobs_page.py | Save successes and Save failures buttons off while running, on with results | AttributeError: no button |
| tests/unit/test_cli_bulk_errors.py | a split Bulk load's parts are joined; no stored results says so | No such command: export |

Red run: `evidence/red-run.md` (2 collection errors and 14 failures before the change; 76 new and changed cases pass after).

## Done when

- [x] A synthetic 100,000 row job with 80,000 successes and 20,000 failures saves both files, with counts 80,000 and 20,000 and every input row number once (`test_an_80k_success_20k_failure_bulk_job_saves_both_files`, 5 s)
- [x] `dlpp job export` and the two Jobs page buttons, matching the approved board (screenshots in `evidence/screenshots/`)
- [x] Full gate green (`bash scripts/check.sh`), apart from the dependency audit, which can't reach its server from this workspace and runs in CI (`evidence/gates.md`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
