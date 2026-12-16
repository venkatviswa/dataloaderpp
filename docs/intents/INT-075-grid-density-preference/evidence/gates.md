# INT-075 gate run

Code in one commit: 5b1c6da. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,329 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 27 files changed, 0 out of scope. Secret scan from a149b92: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. No Salesforce call.

## Done when

- Grid rows sits on the Settings Appearance card with its source: `tests/gui/test_grid_density.py::test_grid_rows_sit_on_the_appearance_card` and `tests/unit/test_ui_settings_view.py`.
- Comfortable is the default, and Compact is saved and tightens every data grid at once, grids made later included: `::test_every_data_grid_is_comfortable_by_default`, `::test_compact_saves_and_shrinks_every_grid_at_once`, `::test_a_grid_made_later_follows_the_choice`, `::test_the_jobs_grids_follow_the_choice`, `tests/unit/test_core_preferences.py` and `tests/unit/test_ui_design_tokens.py`.
- Tables that hold controls keep their height: `::test_tables_with_controls_keep_their_height` and `::test_quick_load_mapping_keeps_its_height`.
- Compact never cuts a line of text: `::test_compact_never_cuts_a_line_of_text`.
- `DLPP_GRID_DENSITY`, the saved value at start and Reset preferences: `::test_a_variable_greys_grid_rows_and_applies_at_start`, `::test_the_saved_density_applies_when_the_window_opens` and `::test_reset_brings_comfortable_back`.
- Red run: `red-run.md`. Screenshots at 1440x900 in `screenshots/`.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
