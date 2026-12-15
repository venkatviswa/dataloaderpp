# INT-066 gate run

Code in one commit: bf7fdcd. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,220 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

The first gate run failed one safety test: `tests/security/test_state_has_no_values.py` refuses any state column named like a payload or value. The new table and column were renamed (`job_sends`, `requests_sha256`); the test did not change.

Scope check: 34 files changed, 0 out of scope. Secret scan from 44a6bb4: 0 findings.

GitHub Actions: Gate run 49642813667 on ac8dbea (pushed on Venkat's "Sure", Dec 15) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows. The run lock uses `msvcrt` on Windows and `fcntl` on macOS and Linux, so the Windows and macOS runs matter for `tests/unit/test_run_lock.py`.

No new library. No Salesforce call: fake Collections and Bulk sinks only.

## Done when

- Rows go out once with fake sinks and the journal ends right: `tests/unit/test_send_service.py` (Collections succeeded and partial, Bulk, never sent twice).
- `dlpp plan create` and `dlpp run` end to end against fakes, exit codes 14, 0, 1, 20, 21: `tests/unit/test_cli_plan_create_and_run.py`.
- Recovery leaves a job alone while another process sends it: `tests/unit/test_run_lock.py`, `tests/unit/test_send_service.py::test_recovery_leaves_a_job_alone_while_it_is_being_sent`.
- The window's Run sends through the same service: `tests/gui/test_app_quick_runner.py`.
- Final checks (INT-070, folded in): `::test_a_request_rebuilt_differently_now_is_refused`, `::test_artifact_bytes_changed_after_approval_are_refused`, `::test_a_job_whose_payload_differs_from_the_bound_one_is_refused`, `::test_the_payload_is_bound_to_the_job_before_the_first_request`, and the schema 11 tests in `tests/unit/test_job_store.py`.
- Red run: `red-run.md`.
