# INT-028 gate run

Code in one commit: 25a05dd. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,963 passed, 2 skipped (88 new or changed). mypy strict, ruff, import contracts, core branch coverage (99% overall) and the secret scan green; `engines/lookups.py` and `connectors/salesforce/lookups.py` are at 100% in the new tests. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. Scope check: 10 files changed, none outside the list.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-028 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific.

## Done when

- Every check code triggered, and resolvable values pass: `tests/unit/test_lookup_engine.py` (`test_ids_resolve_and_pass`, `test_bad_ids_are_not_queried`, `test_id_of_another_object`, `test_id_not_found`, `test_key_not_found`, `test_ambiguous_key_blocks_every_row_using_it`, `test_lookup_on_a_field_that_is_not_a_reference`, `test_lookup_object_not_a_parent`, `test_lookup_key_must_be_a_text_external_id`, the unchecked tests); codes in `tests/unit/test_core_lookups.py`.
- Set-based, bounded, read-only queries: `test_keys_resolve_ignoring_case_once_per_distinct_value`, `test_queries_are_bounded_batches_in_sorted_order`, `test_long_keys_respect_the_character_limit`, `test_batches_*`; GET to the query path only in `test_soql_record_finder.py`.
- Resolved and diagnostics files, no values outside the table: `test_resolved_table_has_lineage_and_one_column_per_lookup`, `test_diagnostics_are_sorted_typed_and_repeatable`, `tests/security/test_lookups_keep_no_values.py`.
- Red run: `red-run.md` (78 failed, 7 passed).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] A key that matches records only by a different case is a match unless the key field is case-sensitive, as Salesforce matches external IDs. Two records whose keys differ only in case make the key ambiguous.
- [Spec] An ID-lookup field such as Account Name is allowed as a key; it is not unique, so the ambiguity check is what protects it.
- [Bugs] A polymorphic field with a parent describe missing marks unmatched prefixes unchecked rather than wrong, since the missing parent might own that prefix.
- [Security] Names go into SOQL only after a strict pattern check; values are escaped (backslash, quotes, control characters). `nextRecordsUrl` is followed only when it is a plain page ID under the same query path. Errors name the HTTP status, never the body or the query.
- [Budget] `LookupReport.queries` counts batches sent, for the API budget work in BUD-01 and the advisor.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
