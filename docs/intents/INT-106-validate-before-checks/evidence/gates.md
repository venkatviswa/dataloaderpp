# INT-106 gate run

Code in one commit: 3f37af1. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 3f37af1, passed 10 of 11 gates. Tests: 5,708 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check of 3f37af1: 14 files changed, 0 out of scope. Secret scan of 3f37af1: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-106, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, one per skin (Standard, Dark, High contrast, Glass): the Validate page with one imported table, no saved mapping and no run at 1440 by 900, with the labelled setup boxes, the Not checked yet tiles and the Nothing checked yet checklist readable. Drawn with a one-off script outside the repository over made-up data.
