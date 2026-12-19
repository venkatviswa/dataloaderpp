# INT-117 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the staged INT-117 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,834 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 26 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-117, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, drawn with a one-off script outside the repository over made-up data at 1440 by 900: Map after opening a copy of another workspace's mapping (Standard and Dark, Export mapping… waiting for a save), and Map with the copy saved and Export mapping… on.
