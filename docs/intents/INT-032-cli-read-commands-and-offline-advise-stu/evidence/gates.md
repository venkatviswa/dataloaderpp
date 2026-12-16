# INT-032 gate run

Code in one commit: fabf292. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,336 passed, 2 skipped, 5 deselected (38 new). mypy strict (170 source files), ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-032 is listed in docs/delivery/ci-owed.md.

No new library. No live Salesforce call: every read goes through fake connections.

Live run owed: the four commands against Venkat's Developer Edition org, with the end-to-end run (INT-046).

## Done when

- The four commands and their exit codes: `tests/unit/test_cli_reads.py`.
- One request with no body for an unchanged object: `test_schema_pull_fetches_then_confirms_unchanged`.
- Wrong org, user or type exits 12 with zero requests: `test_identity_mismatch_blocks_before_any_read`, `tests/unit/test_signin_connect.py`.
- Parity for every CLI-04 command: `test_connected_reads_agree_with_the_services`.
- Freshness and the identity stamp: `tests/unit/test_schema_freshness.py`, `tests/unit/test_schema_cache.py`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] `schema pull` without `--object` fetches the object list in full each time; only object describes are revalidated. Recorded under Departures.
- [Security] File times stand for `checked_at`, so a tool that changes them can make an entry look newer than it is; `--refresh` fetches in full, and a new org, user or API version still clears the cache.
- [Quality] `connected_reads` takes the session's `http` by attribute, since the `OrgSession` protocol only promises `identity()`; a session without it refuses with `sign_in_method_not_built`.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
