# INT-034: Load settings and serializers

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** LDS-01 (assignment rule always sent explicitly, B3), LDS-02 (duplicate-rule header; Bulk gap warned), LDS-03 (insert nulls only for clear-intent fields), LDS-04 (source time zone, day-first or month-first dates, DST flagged), LDS-05 (Collections up to 200 a request; Bulk 2.0 records and bytes per job), LDS-08 (Bulk column delimiter and line ending), LDS-10 (no silent truncation, B4), §9.3 (Collections `allOrNone` always explicit), §11.5
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Before anything is sent, the user should know exactly how each value will be written: whether assignment rules run, whether duplicate rules may be overridden, whether a blank clears a field or leaves it alone, and how a local time becomes UTC. This intent makes those settings one explicit, hashed part of the plan, and turns a ready table into the exact request bodies Salesforce will receive, checked byte for byte by golden tests. Nothing is cut short, guessed or sent by default.

## Scope

- `src/dataloaderpp/core/load_settings.py` (new):
  - `LoadSettings`: assignment (none, active rule, or a named rule with its `01Q` ID), duplicate-rule header (off by default; allow save, include record details, run as current user), `all_or_none`, insert nulls, source time zone (IANA name, or none), date order (year-month-day, day-first, month-first), Bulk column delimiter and line ending, Collections batch size (1 to 200, default 200), Bulk records and bytes per job (bytes at most 100 MB).
  - `to_plan_settings()` and `from_plan_settings()`: every setting goes into the plan as a `load.<name>` pair, defaults included, so the plan hash always records the choice (B3). Reading back refuses a missing, unknown or invalid `load.` key and ignores other keys.
  - `summary_lines()`: the settings in plain words for the plan screen and `dlpp plan show`.
  - `collections_headers()`: `Sforce-Auto-Assign` always (`FALSE`, `TRUE` or the rule ID) and `Sforce-Duplicate-Rule-Header` when asked for.
  - `bulk_job_properties()`: object, operation, external ID field, `columnDelimiter`, `lineEnding`, and `assignmentRuleId` for Case and Lead.
  - `Adapter` (Collections, Bulk 2.0) and `adapter_gaps()`: warnings when a setting cannot be honoured on Bulk 2.0 (duplicate-rule header, "active rule" without an ID, a rule ID on an object other than Case or Lead). INT-035's router shows them.
  - Errors: `load_settings_invalid`, `time_zone_unknown`, `serialization_mapping_invalid`, `serialization_table_invalid`, `serialization_value_invalid`, `payload_column_excluded`, `reference_unsupported`, `row_too_large_for_job`.
- `src/dataloaderpp/engines/load_values.py` (new): the date and time rules, shared by preflight and the serializers. ISO dates always; `d/m/yyyy` or `m/d/yyyy` (with `/`, `.` or `-`) only when the date order says so. Date-times with `Z` or an offset become UTC `yyyy-MM-ddTHH:mm:ss.SSSZ`; a time without a zone is read in the source time zone, and a local time that happens twice or never (DST) is flagged, never guessed. An unknown zone name is refused.
- `src/dataloaderpp/engines/serialization.py` (new):
  - `collections_batches(table, mapping, describe, settings)`: JSON bodies of up to the batch size (`allOrNone` and `attributes.type` always present), or the IDs of each delete batch, each with the lineage numbers of its records in order.
  - `bulk_parts(...)`: UTF-8 CSV parts with the chosen delimiter and line ending, split by records and bytes per job, each with its lineage numbers. Delete parts hold the Id column only.
  - Values: booleans as `true`/`false`, numbers without a leading `+` or zeros (JSON numbers in Collections), dates and date-times as above, lookups with a parent key as a relationship reference (`Parent.Key__c` in CSV, a nested object in JSON). A blank is "no change" (left out of JSON, empty in CSV) unless insert nulls is on and the entry is marked clear on an update or upsert; then JSON `null` and CSV `#N/A`.
  - Refuses, with field names and counts and never a value: a value that does not convert, a value longer than the field (LDS-10), a column marked as kept out of the payload, a polymorphic parent key on Bulk 2.0, and a single row larger than the per-job byte limit.
- `src/dataloaderpp/core/preflight.py`, `src/dataloaderpp/engines/preflight.py`: `PreflightOptions` gains the source time zone and date order. With a zone, a time without one is checked for `datetime_ambiguous` and `datetime_nonexistent` (both blocking) instead of `datetime_without_zone`; with a day-first or month-first order, such dates pass the date check. The defaults keep today's behaviour.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes.

## Out of scope

- Sending anything: the Collections and Bulk 2.0 adapters (INT-036 onward). This intent only builds what they will send.
- Choosing an adapter and the API budget check, which use `adapter_gaps()`: INT-035.
- `dlpp plan` flags and the plan screen that show and set these settings: INT-045 and the 0.4.0 UI intents.
- Set Audit Fields, serial processing and Data Loader settings import (LDS-06, 07, 09): 0.7.0 (0.6.0 before the Dec 25 release order).
- Date-times in a non-ISO layout (such as `31/12/2026 14:00`): a recipe step turns them into ISO first; the date order covers date fields only.
- Salesforce `time` fields: sent as given until a later intent adds their rule.
- Translation tables: INT-030 (DEC-12).

## Constraints

- Core imports stdlib and Pydantic only, so zone names are checked by pattern in core and against Polars' bundled zone database in engines. No new library: Polars carries its own time zone data, so `tzdata` is not needed on Windows.
- Engines import core, Polars, DuckDB and openpyxl only.
- Errors, logs and the summary never hold a record value; counts and field names only.
- Output is deterministic: the same table, mapping, describe and settings give the same bytes, so golden files can pin them.
- Tests that must not change: all existing tests. Assertions that may change: `tests/unit/test_core_preflight.py` pins the number of row checks (19 becomes 21).

## Decisions made before starting

- Defaults: assignment rules off (`Sforce-Auto-Assign: FALSE`), duplicate-rule header not sent, `allOrNone` false, insert nulls off, no source time zone (a time without a zone stays blocked), ISO dates only, comma and LF, 200 records a Collections request, 1,000,000 records and 100,000,000 bytes per Bulk job.
- Bulk 2.0 has no "assignment off" value, so assignment "none" leaves `assignmentRuleId` out; Bulk 2.0 cannot run "the active rule" without an ID, so that is a warning, not a silent change.
- The serializer lives in `engines`, not `connectors/salesforce/serialization` as ARCHITECTURE listed: it is pure data shaping on Polars tables that preflight shares, and connectors may not import engines. The adapters will take its bytes.
- A lookup whose key is the parent's Id is sent as the ID itself.
- Lineage numbers travel with every batch and part, so the job journal can tie each result back to its source row.

## Open questions

- [x] Whether Bulk 2.0 accepts a polymorphic parent key in CSV, and its exact header form: left to the M4 spike. Until then it is refused on Bulk 2.0 (`reference_unsupported`) and works on Collections, which states the parent type in the record.

## Files that change

- src/dataloaderpp/core/load_settings.py
- src/dataloaderpp/core/preflight.py
- src/dataloaderpp/engines/load_values.py
- src/dataloaderpp/engines/serialization.py
- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_load_settings.py
- tests/unit/test_load_values.py
- tests/unit/test_serialization_engine.py
- tests/unit/test_preflight_engine.py
- tests/unit/test_core_preflight.py
- tests/fixtures/serialization/*

## Departures

- `.gitattributes`: new; the golden CSV files are compared byte for byte, so Git must never convert their line endings, which it would on a Windows checkout.
- `serialization_table_invalid` was added to the error list: a table without the lineage column first is refused, as preflight does.
- Three refusals were added while building, each with a test: a text value of exactly `#N/A` on Bulk 2.0 (`looks_like_null`, since Bulk would read it as "clear the field"), a blank Id or upsert key (`key_blank`), and a lookup by a parent's key marked to clear (clear the Id field instead; how Bulk would read a null under a relationship column is not documented).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_load_settings.py | defaults, validation, plan settings round trip, headers, job properties, gaps, summary | module missing |
| tests/unit/test_load_values.py | date orders, offsets to UTC, source zone, DST ambiguous and non-existent, unknown zone | module missing |
| tests/unit/test_serialization_engine.py | golden Collections and Bulk outputs, blanks and clears, splitting, refusals | module missing |
| tests/unit/test_preflight_engine.py | source zone passes naive times, DST flagged, day-first dates pass | unknown `PreflightOptions` fields |
| tests/unit/test_core_preflight.py | 21 row checks | 19 found |

## Done when

- [x] Golden files pin a Collections insert, a Collections update with clears, a Bulk upsert with a lookup reference, a pipe and CRLF Bulk insert and a Bulk delete
- [x] Every setting is in the plan as a `load.` pair and survives the round trip; changing one changes the plan hash
- [x] A local time that happens twice or never is flagged in preflight and refused by the serializers
- [x] A value longer than its field is refused, never cut
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
