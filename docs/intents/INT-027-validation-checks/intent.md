# INT-027: Validation checks

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** VAL-03, VAL-05 (input keys), VAL-07 (row diagnostics, readiness counts, clean export), LDS-10 (no silent truncation), §10 readiness states
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

A mapping can be right and the data still fail: a name too long for its field, a date Salesforce cannot read, a picklist value the org refuses, two rows with the same key. These checks find every such row before anything is sent, say which field and which rule, and give a clean table of the rows that can go. They read the values to test them but never write a value into a finding, a count or a log.

## Scope

- `src/dataloaderpp/core/preflight.py`:
  - `RowCheck` codes and their readiness (table below); `RowState` per row: ready, warning or blocked.
  - `PreflightOptions`: picklist values per record type (from INT-024's UI API call), each a map of field to allowed values, and the record type to assume when a row names none.
  - `CheckCount(code, field, readiness, rows)` and `PreflightReport(readiness, mapping, rows, rows_ready, rows_warning, rows_blocked, counts)`, where `mapping` is the INT-026 `MappingReport` and readiness is the worst of the two.
- `src/dataloaderpp/engines/preflight.py`: `run_preflight(table, mapping, describe, options, *, diagnostics, ready)`:
  - Runs `check_mapping` first, then value checks for every entry whose field is known and whose column is present. Constants are checked as if every row held them.
  - Writes row diagnostics as Parquet (lineage row number, field, code; no values) to `diagnostics`, and the rows with no blocking finding, all columns and payload marks kept, to `ready` (VAL-07 clean export).
  - Works on the workspace's Parquet tables with Polars, column at a time; typed columns from a cast step are read the way the export writes them.

Checks (code: readiness):

| Code | When | Readiness |
|---|---|---|
| `required_blank` | A required field (as INT-026 defines it) is blank on insert or upsert | BLOCKED |
| `key_blank` | `Id` is blank on update or delete, or the upsert key is blank | BLOCKED |
| `duplicate_key` | Two or more rows share an `Id` (first 15 characters) or an upsert key (ignoring case unless the field is case-sensitive); every row in the group | BLOCKED |
| `bad_id` | `Id` is not 15 or 18 letters and digits | BLOCKED |
| `id_wrong_object` | `Id` does not start with the object's key prefix | BLOCKED |
| `too_long` | A text value is longer than the field's length (LDS-10: never cut silently) | BLOCKED |
| `not_a_number` | A number field's value is not a plain decimal number | BLOCKED |
| `not_a_whole_number` | An `int` or `long` field's value has decimals | BLOCKED |
| `number_too_large` | More digits before the point than precision minus scale allows | BLOCKED |
| `too_many_decimals` | More decimals than the field's scale; Salesforce rounds them | WARNING |
| `bad_date` | A date is not a real `YYYY-MM-DD` date | BLOCKED |
| `bad_datetime` | A date-time is not ISO 8601 | BLOCKED |
| `datetime_without_zone` | A date-time has no `Z` or offset (the source time zone setting comes with INT-034, LDS-04) | BLOCKED |
| `bad_boolean` | A checkbox value is not true/false, yes/no or 1/0 (any case) | BLOCKED |
| `picklist_value_invalid` | A restricted picklist value is not allowed (for the row's record type when values were given) | BLOCKED |
| `picklist_value_unlisted` | An unrestricted picklist value is not allowed; Salesforce stores it anyway | WARNING |
| `dependent_value_invalid`, `dependent_value_unlisted` | A dependent picklist value is not allowed for the row's controlling value (restricted, unrestricted) | BLOCKED, WARNING |
| `record_type_unavailable` | A `RecordTypeId` value is not an active, available record type of the object | BLOCKED |

## Out of scope

- Lookup references and ambiguous target external IDs, which need the org: INT-028.
- Translating owners, queues and record types from a source org: INT-030. Until then a `RecordTypeId` value must already be a target record type ID.
- Excluding chosen invalid rows with a manifest and audit trail, and the proposed-change preview: INT-033 (frozen plan) and INT-031 (screens).
- `dlpp mapping check` on a table: INT-032. Load settings (time zone, day-first dates, insert nulls): INT-034.
- Validation rules, flows and duplicate rules in the org (VAL-08, P2).

## Constraints

- Engines import `core` only; no new library.
- No value in a finding, count, diagnostic file, error or log line; field names and codes only. The ready table is a workspace artifact like any other table.
- Deterministic: the same table, mapping, describe and options give the same report and files.
- Tests that must not change: all existing tests.

## Decisions made before starting

- Blank means null or only spaces. A blank is never value-checked: it means "no change", or null when the entry has clear intent (LDS-03).
- Text length counts characters as written, spaces included; nothing is trimmed or cut.
- Numbers, dates, date-times and checkboxes are read after trimming spaces; a number is `[+-]digits[.digits]`, no thousands separators or exponents (locale formats come with INT-034).
- Picklists compare values exactly; a multi-select value is split on `;` and each part checked. Picklist values given for a record type win over describe's active values for rows of that record type.
- A row is blocked by any blocking finding and a warning by any warning; ready rows include warning rows.
- A dependent picklist value is checked only when its controlling field is mapped and not blank in the same row, and only once the value itself passed the picklist check; otherwise there is nothing to check it against, and the picklist finding already covers it.
- The row's record type is its `RecordTypeId` value (first 15 characters) when mapped and not blank, else the default record type in the options, else none (describe's values).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/preflight.py
- src/dataloaderpp/engines/preflight.py
- tests/unit/test_core_preflight.py
- tests/unit/test_preflight_engine.py
- tests/security/test_preflight_keeps_no_values.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_preflight.py` | every code has a readiness; report readiness is the worst of mapping and rows; options refuse bad record type IDs | `core.preflight` missing |
| `tests/unit/test_preflight_engine.py` | each code triggered on a synthetic Account table; blanks skipped; constants checked; record-type picklist values; dependent picklists; duplicate groups; diagnostics and ready files; typed columns; deterministic | engine missing |
| `tests/security/test_preflight_keeps_no_values.py` | planted values never appear in the report, the diagnostics file, errors or logs | module missing |

## Done when

- [x] Every check code in the table has a test that triggers it, and a clean value passes each check
- [x] Diagnostics and ready files written; ready rows keep their lineage and payload marks
- [x] No value leaves through report, diagnostics, errors or logs (security test)
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
