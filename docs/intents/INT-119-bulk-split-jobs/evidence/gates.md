# INT-119 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the staged INT-119 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,907 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 32 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call: every part runs against a fake Bulk sink that answers each create with a new made-up job ID.

## Checked by

- The tests in the TEST_PLAN row for INT-119, and the red run in `red-run.md`.
- Migration V12 adds three columns to `jobs` with defaults, so jobs journaled before this change read as jobs with no parts (`tests/unit/test_job_store.py`).
- No screenshots: the only screen change is the Jobs page's Parts of this load card, which `tests/gui/test_jobs_parts.py` checks through the real widgets.
