# INT-098 gate run

Code in one commit: 028b135. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 028b135, passed 10 of 11 gates. Tests: 5,652 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check of 028b135: 14 files changed, 0 out of scope. Secret scan of 028b135: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-098, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, one per skin (Standard, Dark, High contrast, Glass): the Load step with Plan this load open on a table Validate handed on, as the screenshot script draws it (`INT-098-ready-*` after the check). Drawn at the final head (0e4eaef) with a one-off script outside the repository over made-up data.
