# INT-120 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the staged INT-120 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,913 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 19 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call: the Bulk jobs are sent to a fake sink and the schema saved for the target is stood in for by the test's own describe.

## Checked by

- The tests in the TEST_PLAN row for INT-120, and the red run in `red-run.md`.
- CLI only, so no screenshots. The Jobs page uses the same `BulkUploads` class, moved to `bootstrap.py`; its tests in `tests/gui/test_app_quick_runner.py` and `tests/unit/test_ui_jobs_view.py` pass unchanged apart from where they look the class up.
