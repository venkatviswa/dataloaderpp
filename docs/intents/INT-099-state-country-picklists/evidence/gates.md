# INT-099 gate run

Code in one commit: 1f1c10b. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 0e4eaef, the last of the Dec 17 fixes, which holds this intent's commit 1f1c10b, passed 10 of 11 gates. Tests: 5,685 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. No gate was run on this commit alone; the code is unchanged in 0e4eaef apart from the later fixes listed in the intent ledger.

Scope check of 1f1c10b: 18 files changed, 0 out of scope. Secret scan of 1f1c10b: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-099, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, one per skin (Standard, Dark, High contrast, Glass): Validate on a synthetic describe with state and country picklists: state codes sent to BillingState are blocked as "Code sent to a name field". Drawn at the final head (0e4eaef) with a one-off script outside the repository over made-up data.
