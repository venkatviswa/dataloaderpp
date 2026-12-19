# INT-121 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the staged INT-121 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,930 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 29 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call: imports read made-up files in a temporary folder.

## Checked by

- The tests in the TEST_PLAN row for INT-121, and the red run in `red-run.md`.
- The existing GUI tests that import a file now wait for the worker (`wait_for_import` in `tests/gui/conftest.py`) and pass unchanged otherwise.
- Screenshots in `screenshots/`, made from synthetic data at 1,440 × 900: the import bar in Standard and Dark, and the bar while a cancel is under way.
- The parse is not streamed, so the bar can't show how far it got; it names the file and its size with a busy bar.
