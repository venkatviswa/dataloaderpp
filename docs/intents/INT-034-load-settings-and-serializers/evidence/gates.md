# INT-034 gate run

Code in one commit: c6b80d8. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,287 passed, 2 skipped (77 new). mypy strict, ruff, import contracts, core branch coverage and the secret scan green; `core/load_settings.py` 99%, `engines/load_values.py` 100%, `engines/serialization.py` 98%, `engines/preflight.py` 98%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-034 is listed in docs/delivery/ci-owed.md. The golden files are the one Windows-sensitive part, which is why `.gitattributes` keeps their line endings.

## Done when

- Golden files pin a Collections insert (two batches), a Collections update with clears, a Bulk upsert with a parent key, a pipe and CRLF Bulk insert and a Bulk delete: `test_golden_*` in `tests/unit/test_serialization_engine.py`, comparing bytes exactly.
- Every setting is a `load.` pair and survives the round trip; a change changes the plan hash: `test_every_setting_goes_into_the_plan_defaults_included`, `test_plan_settings_round_trip`, `test_a_changed_setting_changes_the_plan_hash` (`tests/unit/test_core_load_settings.py`).
- A local time that happens twice or never is flagged in preflight and refused by the serializers: `test_source_time_zone_reads_times_without_a_zone` (`tests/unit/test_preflight_engine.py`), `test_daylight_saving_times_are_refused`, `test_daylight_saving_gaps_and_repeats_are_flagged_never_guessed` (`tests/unit/test_load_values.py`).
- A value longer than its field is refused, never cut: `test_too_long_is_refused_never_cut`, on both serializers, with no value in the message.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] LDS-04 asks for a preview of converted values. Preflight now flags every value that would not convert; showing the converted value beside the source is for the plan screen (0.4.0 UI intents), which can call the same rules.
- [Spec] LDS-01 on Bulk 2.0: "none" leaves `assignmentRuleId` out, the only off the API documents. Whether Bulk runs the active rule when it is omitted is part of the M4 spike; until then the summary says what is sent.
- [Spec] LDS-05: Collections stops at 200 a request; Bulk parts stop at the records and bytes per job. The API budget (BUD-01 to 05) is INT-035.
- [Bugs] Numbers keep their written precision (`1200.50` stays `1200.50`); scale and precision are preflight's checks (`too_many_decimals`, `number_too_large`), not rewritten here.
- [Bugs] Duplicate IDs in a delete are not merged; preflight's `duplicate_key` already blocks them.
- [Performance] `collections_batches` reads the table's rows into memory at once. Collections is for small loads; the router (INT-035) sends large ones to Bulk, which encodes row by row.
- [Security] Errors carry field names, check codes and counts only; the serializers log nothing. A text value of exactly `#N/A` is refused on Bulk so data can never clear a field by accident.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
