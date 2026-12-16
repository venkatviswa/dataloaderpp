# INT-091 gate run

Code in one commit: 0443d7b. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 0443d7b, passed 10 of 11 gates. Tests: 5,579 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 17 files changed, 0 out of scope. Secret scan of 0443d7b: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- The new tests keep the right rows (is blank counts spaces, contains, starts with, ends with, is one of), a null passing only the null and blank tests: `tests/unit/test_filter_builder.py::test_each_new_test_keeps_the_right_rows`, `::test_remove_rows_with_any_condition`.
- Ignore case, and case counting by default: `test_filter_builder.py::test_ignore_case`, `::test_case_counts_by_default`; on screen, `tests/gui/test_filter_builder.py::test_ignore_case_and_removing_a_card`.
- Conditions that don't fit are refused; old recipes still run: `test_filter_builder.py::test_conditions_that_do_not_fit_are_refused`, `::test_old_tests_run_as_before`, `::test_a_recipe_without_ignore_case_still_parses`.
- Each condition is counted in the preview: `test_filter_builder.py::test_the_preview_counts_each_condition`; on screen, `tests/gui/test_filter_builder.py::test_each_card_counts_its_rows_and_the_total_shows`.
- Tests in words, old null tests only when used, Keep or Remove a choice: `test_filter_builder.py::test_the_editor_offers_the_tests_in_words`, `::test_old_null_tests_show_only_when_a_step_uses_them`, `::test_ignore_case_and_keep_are_in_the_form`; `tests/gui/test_filter_builder.py::test_a_condition_is_a_card_with_the_tests_in_words`, `::test_the_value_shows_only_when_the_test_takes_one`, `::test_keep_or_remove_is_a_choice`.
- Filter by this column fills the first card: `tests/gui/test_filter_builder.py::test_filter_by_this_column_fills_the_first_card`.
- Two cards fit the editor at 1440 px: `tests/gui/test_filter_builder.py::test_two_cards_fit_the_editor_panel`.
- Red run: `red-run.md`. Screenshot in `screenshots/`: a filter with two cards (BillingState is Maryland, any of, Name is blank), each with its count and the total, drawn offscreen as the approved mockup draws it.
