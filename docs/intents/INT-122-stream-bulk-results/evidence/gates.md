# INT-122 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the INT-122 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,951 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 24 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library (gzip through the standard library's `zlib`). Synthetic data only. No Salesforce call: the transport tests use the fake connection factory the sign-in tests use.

## Checked by

- The tests in the TEST_PLAN row for INT-122, and the red run in `red-run.md`.
- All of `tests/security` passed unchanged, including `test_bulk_ingest_no_values.py` (send-only transport) and `test_bulk_query_read_only.py` (the reason query pages moved to INT-123).
- Peak memory in `test_an_80_mb_result_file_is_kept_with_flat_memory` is measured with `tracemalloc` and stays under 50 MB while the stored artifact is over 64 MiB.
- No UI change, so no screenshots.
