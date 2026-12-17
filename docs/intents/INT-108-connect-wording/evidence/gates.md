# INT-108 gate run

Code in one commit: e7b39be. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of e7b39be, passed 10 of 11 gates. Tests: 5,729 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check of e7b39be: 25 files changed, 0 out of scope. Secret scan of e7b39be: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call; the window tests sign in through the fake Salesforce CLI.

## Checked by

- The tests in the TEST_PLAN row for INT-108, and the red run in `red-run.md` (the new names could not be imported before the change, and the changed tests failed on the old words).
- Screenshots in `screenshots/`, drawn with one-off scripts outside the repository over made-up data at 1440 by 900: Map with a table and no connected org (Standard and Dark), the main button before a sign-in, with a saved sign-in not yet checked this session and once verified (Standard), and the Map and Load tips (Standard).
