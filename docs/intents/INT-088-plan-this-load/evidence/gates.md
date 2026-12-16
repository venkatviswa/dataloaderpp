# INT-088 gate run

Code in one commit: 90dbc97. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 90dbc97, passed 10 of 11 gates. Tests: 5,504 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 33 files changed, 0 out of scope. Secret scan of 90dbc97: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. Synthetic data only. No Salesforce call: the check reads the schema saved on this computer, and the runner in the tests is a stand-in.

## Checked by

- Validate hands on only after a clean run, with the clean rows as a new table, the run's mapping version and the count left out: `tests/unit/test_validation_hand_off.py`.
- The load starts at the check from that table, with the mapping's object, operation and upsert key, and the plan lines; a wrong code approves nothing and the typed code hands the job to the runner once; production stays read-only: `tests/unit/test_plan_this_load.py`.
- The panel opens on the hand-off, checks, asks for the code and runs; a workspace change closes it; Run sits in the step footer and stays off until the code is typed; the window still fits 900 px after the check: `tests/gui/test_plan_this_load.py`.
- The README's seven pictures: `tests/unit/test_examples_tutorial.py`.
- Red run: `red-run.md`. Load with the panel, before and after the check, was drawn offscreen at 1440x900 and looked right against the approved step-flow mockups; Venkat's look in his hand test is still to come.
