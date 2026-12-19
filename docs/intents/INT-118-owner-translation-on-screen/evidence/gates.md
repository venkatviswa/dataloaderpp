# INT-118 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 19, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the staged INT-118 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,876 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 39 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call: Check owners is tested against a fake user reader.

## Checked by

- The tests in the TEST_PLAN row for INT-118, and the red run in `red-run.md`.
- Screenshots in `screenshots/`, drawn with a one-off script outside the repository over made-up data at 1440 by 900, against board 06: Map with Owner Email matched by Email before Check owners (Standard), after Check owners with the counts and the values listed (Standard and Dark), and with a default queue named and owners checked again (Standard).
