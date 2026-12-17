# INT-112 gate run

Code in one commit: ea28f5f. Cloud workspace, Linux x86_64, CPython 3.14, Dec 17, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run once for the whole Dec 17 fix batch (INT-109 to INT-115) in a clean worktree of eeb7779, the batch's last code commit, which holds this one. It passed 10 of 11 gates. Tests: 5,785 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Departure from one gate per intent: the seven fixes came from one hand test and were built back to back, so the gate ran once on the batch head. Each commit had its own scope check (0 out of scope), secret scan (0 findings) and its targeted tests run before it was made.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The tests in the TEST_PLAN row for INT-112, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, drawn with a one-off script outside the repository over made-up data at 1440 by 900: Import with a table open (Current file, Replace this file, Add another table) and Profile after an import with the rail lit on Profile (each skin).
