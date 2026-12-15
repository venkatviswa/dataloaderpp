# INT-069 gate run

Code in one commit: 0b1b7ff. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,244 passed, 2 skipped, 5 deselected (17 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 24 files changed, 0 out of scope. Secret scan from 43accfa: 0 findings.

GitHub Actions: Gate run 49658335134 on 7814b49 (pushed on Venkat's "Sure let's do it", Dec 15) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows.

No new library. No Salesforce call.

## Done when

- Unknown results wait for a confirm: `tests/unit/test_quick_load_service.py::test_unknown_results_need_acceptance_before_the_plan`, `::test_accepted_unknown_results_freeze_the_plan`, `::test_accepting_unknown_never_lets_blocked_rows_through`; the page: `tests/unit/test_ui_quick_load_view.py::test_unknown_results_wait_at_the_check_for_acceptance`, `::test_accepting_unknown_results_drafts_the_plan`, `tests/gui/test_quick_load_page.py::test_unknown_results_wait_for_a_confirm_before_the_plan`; the command: `tests/unit/test_cli_plan_create_and_run.py::test_create_refuses_unknown_results_without_accept_unknown`, `::test_accept_unknown_plans_but_never_approves`.
- Every warning counted: `tests/unit/test_quick_load_service.py::test_the_warnings_count_validation_and_mapping_as_well_as_the_advisor`, `tests/unit/test_ui_quick_load_view.py::test_the_approval_counts_every_warning`.
- Red run: `red-run.md`. Screens: `screenshots/`.
