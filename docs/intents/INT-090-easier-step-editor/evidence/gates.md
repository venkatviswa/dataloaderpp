# INT-090 gate run

Code in one commit: 0c3018d. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 0c3018d, passed 10 of 11 gates. Tests: 5,547 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 17 files changed, 0 out of scope. Secret scan of 0c3018d: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call.

## Checked by

- Columns at a step follow the steps before it: `tests/unit/test_ui_prepare_editor.py::test_columns_after_follows_the_steps_that_change_names`, `::test_reorder_puts_its_columns_first_and_off_steps_change_nothing`, `::test_a_new_step_picks_from_the_columns_after_every_earlier_step`, `::test_editing_a_step_offers_the_columns_before_it`, `::test_a_column_the_step_names_that_is_gone_stays_listed`, `::test_one_column_fields_pick_from_the_same_list`; on screen, `tests/gui/test_prepare_editor.py::test_columns_are_picked_from_a_list_in_click_order`, `::test_a_one_column_field_is_a_fixed_picker`.
- Options in words, the error choice with a note each: `test_ui_prepare_editor.py::test_the_error_choice_reads_in_words_with_notes`, `::test_other_choices_read_in_words`, `::test_no_choice_shows_a_code`; `test_prepare_editor.py::test_the_error_choice_is_radio_buttons_with_notes`.
- Settings hidden until they apply and saved at their defaults: `test_ui_prepare_editor.py::test_cast_shows_decimal_places_and_true_words_only_when_they_apply`, `::test_a_hidden_setting_is_left_at_its_default`, `::test_map_values_hides_its_error_choice_unless_unmapped_fails`, `::test_duplicates_hide_the_order_column_unless_it_is_used`; `test_prepare_editor.py::test_a_field_appears_when_it_applies`.
- A preview before Apply: `test_ui_prepare_editor.py::test_a_new_step_is_previewed_before_apply`, `::test_an_unfinished_step_says_how_to_see_the_preview`, `::test_editing_a_step_previews_the_change_in_place`; `test_prepare_editor.py::test_the_step_is_previewed_before_apply`.
- Delete only for a saved step, Add step for a new one: `test_ui_prepare_editor.py::test_delete_shows_only_for_a_saved_step_and_add_names_itself`; `test_prepare_editor.py::test_delete_shows_only_for_a_saved_step`.
- Add step search and descriptions: `test_ui_prepare_editor.py::test_every_add_step_entry_has_a_description`, `::test_add_step_search_matches_names_and_descriptions`; `test_prepare_editor.py::test_the_add_step_menu_has_descriptions_and_search`.
- A column's right-click steps: `test_ui_prepare_editor.py::test_a_column_header_offers_steps_for_that_column`; `test_prepare_editor.py::test_a_preview_column_offers_steps_for_it`.
- Replay all asks before dropping rows: `test_ui_prepare_editor.py::test_replay_asks_before_a_recipe_drops_rows`; `test_prepare_editor.py::test_replay_asks_before_dropping_rows`.
- Red run: `red-run.md`. Screenshots in `screenshots/`: the editor drawn offscreen on a Change type step, with columns from a list and the error choice as radio buttons with notes, as the approved mockup draws it.
