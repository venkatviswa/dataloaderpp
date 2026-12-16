# INT-030 gate run

Code in one commit: f959d3c. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 3,066 passed, 2 skipped (78 new, 6 added or changed in existing files). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% overall, `core/xref.py` 96%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-030 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific.

## Done when

- Every reference type builds a table with each status: `tests/unit/test_xref_engine.py` (users with the suffix rule, email collisions, queues among queues only, record types by object and name, the standard price book by flag, duplicate product codes, source not found).
- Missing, ambiguous and inactive owners block unless an override or the default owner covers them: `test_rows_that_cannot_be_translated_block`, `test_overrides_map_or_exclude_by_source_key`, `test_the_default_owner_covers_owners_only`, `test_a_queue_cannot_be_the_default_owner_of_a_user_only_field`.
- Stable version, stale on rebind or refresh: `tests/unit/test_core_xref.py`.
- Reports by status and type with no values: `test_report_counts_entries_by_reference_type_and_status`, `tests/security/test_xref_keeps_no_values.py`.
- `dlpp validate --kind xref-overrides` and the published schema: `test_validate_translation_overrides`, `test_published_xref_overrides_schema_matches_the_model`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Override target keys use the table's user key field (Username by default), not always Username; the default owner is always a username, as DEC-12's setting names it.
- [Spec] Non-owner IDs are checked by their key prefix (012 record types, 01s price books, 01t products), so an ID of another object is `xref_wrong_type` rather than `xref_not_in_table`.
- [Bugs] A value given both as 15 and 18 characters is asked once, as the 18-character form.
- [Security] Names go into SOQL only after a pattern check; values are escaped; conditions come from a closed list; `nextRecordsUrl` is followed only under the same query path. Errors name the HTTP status or an override's position, never a key.
- [Budget] `BuildOutcome.queries` counts every query sent, refused ones included.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
