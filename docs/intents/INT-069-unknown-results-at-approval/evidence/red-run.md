# INT-069 red run

The new tests run on the working tree before the change, with only the new error class added so the test files import. All 17 fail.

```text
FAILED tests/unit/test_core_quick_load.py::test_every_refusal_has_an_exit_code
FAILED tests/unit/test_quick_load_service.py::test_unknown_results_do_not_block_the_check
FAILED tests/unit/test_quick_load_service.py::test_a_clean_check_has_no_unknowns
FAILED tests/unit/test_quick_load_service.py::test_unknown_results_need_acceptance_before_the_plan
FAILED tests/unit/test_quick_load_service.py::test_accepted_unknown_results_freeze_the_plan
FAILED tests/unit/test_quick_load_service.py::test_accepting_unknown_never_lets_blocked_rows_through
FAILED tests/unit/test_quick_load_service.py::test_the_warnings_count_validation_and_mapping_as_well_as_the_advisor
FAILED tests/unit/test_ui_quick_load_view.py::test_unknown_results_wait_at_the_check_for_acceptance
FAILED tests/unit/test_ui_quick_load_view.py::test_accepting_unknown_results_drafts_the_plan
FAILED tests/unit/test_ui_quick_load_view.py::test_a_clean_check_never_asks_to_accept_unknown
FAILED tests/unit/test_ui_quick_load_view.py::test_the_approval_counts_every_warning
11 failed, 49 passed in 6.52s

FAILED tests/unit/test_cli_plan_create_and_run.py::test_create_refuses_unknown_results_without_accept_unknown
FAILED tests/unit/test_cli_plan_create_and_run.py::test_create_in_text_lists_the_unknown_results_and_the_option
FAILED tests/unit/test_cli_plan_create_and_run.py::test_accept_unknown_plans_but_never_approves
FAILED tests/unit/test_cli_plan_create_and_run.py::test_accept_unknown_never_plans_a_blocked_check
4 failed, 13 passed in 6.47s

FAILED tests/gui/test_quick_load_page.py::test_unknown_results_wait_for_a_confirm_before_the_plan
FAILED tests/gui/test_quick_load_page.py::test_a_clean_check_shows_no_unknown_card
2 failed, 11 passed in 2.79s
```

Before the change a check with an unknown row drafted the plan at once, and its approval read "No warnings".
