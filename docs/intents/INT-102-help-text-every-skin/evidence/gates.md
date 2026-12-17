# INT-102 gate run

Code in one commit: f51ecc1. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of f51ecc1, passed 10 of 11 gates. Tests: 5,660 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check of f51ecc1: 10 files changed, 0 out of scope. Secret scan of f51ecc1: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-102, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, one per skin (Standard, Dark, High contrast, Glass): the user guide in each skin at 900 by 700 (Glass shown light), with the page and text readable. Drawn at the final head (0e4eaef) with a one-off script outside the repository over made-up data.
