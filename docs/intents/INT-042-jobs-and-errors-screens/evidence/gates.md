# INT-042 gate run

Code in one commit: f8a36a1. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,739 passed, 2 skipped, 5 deselected (31 new). mypy strict (194 source files), ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-042 is listed in docs/delivery/ci-owed.md.

No new library, no new icon. No Salesforce call: Bulk and Collections clients are fakes.

Hand look owed: Venkat's look at the Jobs page on his Mac. Nothing in the window starts a job yet, so the look needs jobs made by a test or, later, by `dlpp run`.

## Done when

- Mockup 08 in the window: `tests/gui/test_jobs_page.py::test_the_page_matches_mockup_08`, `::test_jobs_is_a_real_screen_in_the_window`; screenshots in four skins.
- Cancel: `::test_cancel_through_the_button_writes_the_request_once`, `::test_declining_the_cancel_changes_nothing`, `tests/unit/test_ui_jobs_view.py::test_cancel_is_offered_only_for_a_running_bulk_job`, `tests/unit/test_bulk_cancel.py::test_cancel_requested_while_watching_aborts_once_then_collects`, `::test_a_failed_abort_keeps_watching_until_the_job_ends`, `::test_no_cancel_means_no_abort`, `::test_resume_a_job_whose_cancel_was_asked_while_away`.
- Retry: `tests/gui/test_jobs_page.py::test_retry_makes_a_table_and_starts_no_job`, `tests/unit/test_ui_jobs_view.py::test_retry_makes_a_table_and_never_a_job`.
- Close and reopen: `tests/gui/test_jobs_page.py::test_close_and_reopen_during_a_job_sends_nothing_again`, `tests/unit/test_ui_jobs_view.py::test_reopening_turns_a_submitting_job_into_unknown_once`.
- No retarget (ENV-06): `tests/gui/test_jobs_page.py::test_the_tree_selection_never_retargets_an_open_job`, `tests/unit/test_ui_jobs_view.py::test_selecting_another_job_keeps_each_jobs_own_target`.
- Values (ENV-08): `tests/gui/test_jobs_page.py::test_reveal_is_hidden_until_confirmed_and_logged_without_values`, `tests/unit/test_job_reveal.py` (5 tests), `tests/unit/test_ui_jobs_view.py::test_reveal_needs_a_confirm_once_per_job`.
- Accounting and errors: `tests/unit/test_ui_jobs_view.py::test_counts_add_up_to_the_planned_rows`, `::test_error_groups_carry_rows_and_what_the_code_usually_means`, `::test_unlisted_codes_point_at_the_failure_file`, `::test_a_bulk_job_says_its_errors_need_the_connected_schema`.
- Red run: `red-run.md`. Screenshots: `screenshots/` (four skins and the Unknown job).

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] The 5 second refresh kept running on a page that was hidden or closed, and read a job store that had already shut; it now runs only while the page is on screen (`test_the_refresh_timer_runs_only_while_the_page_is_on_screen`).
- [Quality] At 1,440 px with both panels open the target wrapped word by word, the approval line was cut off and the error meanings were clipped; the header is now a grid with the approval on its own line, the state sits under the title, and the selected error's meaning is written in full under the table.
- [Quality] Cancel job showed, greyed, on finished jobs; it now shows only when it can act.
- [Quality] "1 rows" now reads "1 row".

Known gap: recovery on open could mark a job Unknown while another process runs it. Recorded in BACKLOG as the run lock, due with `dlpp run`.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
