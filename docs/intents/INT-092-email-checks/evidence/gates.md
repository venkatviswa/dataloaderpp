# INT-092 gate run

Code in one commit: 4f61ebc. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 4f61ebc, passed 10 of 11 gates. Tests: 5,609 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 22 files changed, 0 out of scope. Secret scan of 4f61ebc: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- Each rule, and 80 characters as the limit: `tests/unit/test_email_checks.py::test_each_rule`, `::test_eighty_characters_is_the_limit`.
- Tidying: `test_email_checks.py::test_the_domain_is_lowercased_and_the_local_part_kept`, `::test_the_whole_address_when_picked`.
- A bad address stops by default (naming no address), is set aside with its rule's code, or is cleared with the row kept: `test_email_checks.py::test_stop_is_the_default`, `::test_set_bad_rows_aside`, `::test_clear_keeps_the_row`, `::test_clear_takes_no_error_choice`, `::test_the_step_is_in_recipes`.
- Validate blocks a bad address on an email field, not on a text field: `test_email_checks.py::test_a_bad_email_blocks_in_validate`, `::test_a_text_field_is_not_checked`.
- The final pre-send check refuses one: `test_email_checks.py::test_the_final_check_refuses_a_bad_email`.
- The check reads in words in Validate and the Advisor: `test_email_checks.py::test_the_check_reads_in_words`.
- Prepare offers it in Values and first for a mail column; the bad-address choice is three radio buttons and "clear the address" saves and shows again: `test_email_checks.py::test_check_emails_is_offered_in_values`, `::test_a_mail_column_suggests_check_emails_first`, `::test_the_bad_address_choice_is_three_radios`; on screen, `tests/gui/test_email_checks.py::test_the_bad_address_choice_is_three_radio_buttons`, `::test_clear_the_address_is_saved_and_shown_again`.
- Red run: `red-run.md`. Screenshot in `screenshots/`: Check emails on a synthetic Email column with "Set those rows aside", the preview showing tidied domains and bad rows set aside, as the approved mockup draws it. It was drawn with a one-off script outside the repo, because the screenshot script's sample table has no email column.
