# INT-055 gate run

Code in one commit: 1298965. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,708 passed, 2 skipped, 5 deselected (43 new). mypy strict (192 source files), ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-055 is listed in docs/delivery/ci-owed.md.

No new library. Two more Lucide 1.91.0 icons (ellipsis, chevron-down), copied unchanged under the approved Lucide bundling. No Salesforce call.

Hand look owed: Venkat's look at the new banding, lists, check boxes and the Environment Manager on his Mac.

## Done when

- Banding and contrast: `tests/unit/test_ui_skins.py::test_text_on_the_row_band_meets_the_contrast_minimum`, `tests/gui/test_polish_two.py::test_tables_and_trees_band_their_rows`, `::test_banding_reaches_a_table_made_later`.
- Drop-down lists: `tests/unit/test_ui_skins.py::test_stylesheet_bands_rows_and_draws_boxes_and_lists`, `tests/gui/test_polish_two.py::test_drop_down_lists_are_frameless_with_stylesheet_rows`.
- Check boxes: `::test_check_boxes_get_a_tick_in_every_skin`, `tests/unit/test_ui_skins.py::test_stylesheet_without_a_tick_image_still_draws_the_box`.
- Panels and borders: `tests/unit/test_ui_skins.py::test_standard_and_glass_panels_stand_apart_from_the_window`, `::test_controls_have_a_border_that_shows`.
- Home and Assign: `tests/gui/test_polish_two.py::test_home_offers_add_client_while_there_is_none`, `::test_home_has_no_add_client_once_a_client_exists`, `::test_home_add_client_adds_and_selects_it`, `::test_an_empty_recent_card_is_a_short_hint`, `::test_assign_offers_to_create_a_client_when_none_exist`, `::test_assign_without_a_client_can_be_declined`.
- Widths: `::test_settings_buttons_keep_their_natural_width`, `::test_the_status_bar_skin_picker_is_compact`, `::test_the_add_environment_dialog_fits_its_title`, and `tests/gui/test_ui_polish.py::test_the_work_pages_fit_1440_with_both_panes_open`.
- Environment Manager: `tests/unit/test_ui_environments.py::test_the_add_menu_follows_the_selection`, `::test_an_archived_selection_only_offers_a_client`, `::test_details_name_one_main_button`, `::test_an_archived_node_has_no_main_button`, `tests/gui/test_polish_two.py::test_one_add_button_whose_menu_follows_the_selection`, `::test_adding_an_environment_from_the_add_menu`, `::test_a_row_menu_button_shows_on_hover`, `::test_row_menu_point_is_inside_the_tree`, `::test_details_show_one_main_button_and_more`, `::test_an_empty_tree_offers_the_first_client`.
- Red run: `red-run.md`. Screenshots: `screenshots/` (four skins).

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Quality] The details' main button first laid out at the panel's full width before the layout ran; it now keeps its own size.
- [Quality] The row "…" could be placed for a row inside a closed branch; it now hides when the row isn't on screen.
- [Quality] Qt's menu arrow crowded the word More; More now shows Lucide's chevron after the word, and the row button shows Lucide's ellipsis.
- [Security] The tick image is written to a private temporary folder made per run (`tempfile.mkdtemp`), never to the data folder or a shared path.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
