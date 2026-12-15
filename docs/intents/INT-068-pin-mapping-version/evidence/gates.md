# INT-068 gate run

Code in one commit: 31ac0a7. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,227 passed, 2 skipped, 5 deselected (7 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 18 files changed, 0 out of scope. Secret scan from ac8dbea: 0 findings.

GitHub Actions: Gate run 49658335134 on 7814b49 (pushed on Venkat's "Sure let's do it", Dec 15) green on all five jobs: full gate on Linux, Windows and macOS, headless CLI on Linux and Windows.

No new library. No Salesforce call.

## Done when

- One version from check to plan: `tests/unit/test_quick_load_service.py::test_a_check_pins_the_version_it_was_given`, `::test_a_check_with_no_version_names_the_newest_it_used`, `::test_the_frozen_plan_names_the_checked_version`; the page: `tests/unit/test_ui_quick_load_view.py::test_the_page_checks_the_version_it_saved`; the command: `tests/unit/test_cli_plan_create_and_run.py::test_create_freezes_the_version_it_saved_from_the_file`.
- A changed mapping is refused before a plan: `::test_a_mapping_changed_after_the_check_is_refused`, `::test_a_plan_for_another_mapping_hash_is_refused`.
- Red run: `red-run.md`.
