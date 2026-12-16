# INT-081 gate run

Code in one commit: f0ca858. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,353 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 27 files changed, 0 out of scope. Secret scan from e2e3954: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. Made-up data only. No Salesforce call. Venkat saw the draft and said yes to committing it with the standard Apache 2.0 LICENSE on Dec 16.

## Checked by

- `dlpp` on its own prints the welcome and first commands, in text and JSON: `tests/unit/test_cli_stub.py::test_main_prints_the_welcome_and_returns_zero`, `tests/unit/test_cli_main.py::test_no_command_prints_the_welcome`, `::test_no_command_in_json_gives_the_version_and_first_commands`.
- The packaged smoke check looks for the welcome: `tests/unit/test_spike_smoke_bundle.py::test_console_output_must_carry_the_welcome`.
- The export warning names 0.5.0: `tests/unit/test_cli_offline.py::test_export_parquet_by_option_and_text_warning`.
- The tutorial runs end to end with the guide's numbers (42 rows in, 37 out): `tests/unit/test_examples_tutorial.py::test_the_tutorial_runs_offline_with_the_numbers_the_guide_quotes` and `::test_the_guide_quotes_the_same_commands_and_numbers`.
- The examples hold made-up data only: `::test_the_examples_hold_made_up_data_only`.
- The LICENSE the README names is there: `::test_the_repo_carries_the_apache_license_the_readme_names`.
- Red run: `red-run.md`.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
