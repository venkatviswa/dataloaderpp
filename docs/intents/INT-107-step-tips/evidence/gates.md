# INT-107 gate run

Code in one commit: 94fd283. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 94fd283, passed 10 of 11 gates. Tests: 5,713 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check of 94fd283: 15 files changed, 1 out of scope (BUILD_STATUS.md, now listed under Files that change). Secret scan of 94fd283: 0 findings.

GitHub Actions: runs after the push Venkat approved on Dec 17 ("Yes"). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-107, and the red run in `red-run.md` (the test file could not import `step_need` before the change).
- Screenshots in `screenshots/`, one per skin (Standard, Dark, High contrast, Glass): the Map page at 1440 by 900 with each of the six step tips shown over the strip in turn. Drawn with a one-off script outside the repository over made-up data.
