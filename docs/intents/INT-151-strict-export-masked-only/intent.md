# INT-151: Strict workspaces export only an approved masked table

- **Release:** 0.6.0 (privacy studio), on the current branch
- **SPEC IDs:** SQL-09, NBK-02, §8 client policy (`allow_raw_export: false`), REL-03
- **ADRs touched:** none
- **Size:** half a day
- **Status:** built locally Dec 26, 2026 (Venkat's "Yes, build all three"); not pushed
- **Mockup:** none (refusal text only)

## Why

Venkat, Dec 26, 2026, "Yes, build all three": the third was refusing exports of anything but
an approved masked table from a strict privacy workspace. Before this, Export wrote any
table plain, an unmasked one in a strict workspace included.

## Scope

- `ExportService` takes the strict release check and calls `check_export` before any file
  is written. In a strict workspace only an approved masked table, or Validate's clean rows
  or a retry table cut from one with unchanged rows and columns, can be exported. Anything
  else is refused with "This workspace is in strict privacy mode, so only an approved masked
  table can leave it." and the reason; the CLI exits 11.
- An approved masked table's manifest no longer carries the `unmasked` warning; every
  other export still does. The CLI warning no longer says masking comes in 0.6.0.
- Every caller gets the checked service from `offline_services` (and `export_service`):
  `dlpp export`, `dlpp query --out`, Validate's Export clean rows and Export issue rows,
  the Query page's export of a result, and its export of a Bulk query table.

## Out of scope (reported to Venkat, not decided)

- A job's saved successes and failures files (`dlpp job export`, Jobs page): unchanged. In a
  strict workspace a job can only load an approved masked table, so these files hold masked
  values, Salesforce's record IDs and messages. Refusing them would take away the failures
  file people fix rows from.
- The Query page's Copy button copies result values to the clipboard; SQL-09 says copy is
  masked or blocked in strict mode. Not changed here.
- Export issue rows from an approved masked table is refused, because the issue table adds
  a column naming the checks, so it is no longer an unchanged cut of the masked table.

## Constraints

- No new library. Nothing sent to Salesforce.
- Tests that must not change: all of `tests/security/`; this intent only adds to it.

## Decisions made before starting

- The check is the one a strict load uses (`StrictReleaseService.released_report`), so a
  table that can be loaded can be exported and nothing else.

## Open questions

- None.

## As built

- `application/exports/service.ExportRelease` (protocol) and `release=` on `ExportService`;
  the check runs after the table is found and before the target or manifest is touched.
- `tests/security/test_strict_export_refused.py`: imported table refused with no file or
  manifest; masked table without a matching approval refused; approved masked table and its
  clean rows exported with no warning; issue rows refused; not strict unchanged; the
  load-ready CSV refused; the app's and CLI's service built with the check.
- `tests/unit/test_cli_load_ready.py`: `dlpp export`, plain and `--load-ready`, exits 11 in
  a strict workspace and writes nothing.
