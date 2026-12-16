# INT-074 gate run

Code in one commit: 8ba8e86. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,310 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 24 files changed, 0 out of scope. Secret scan from 6555a71: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file. No Salesforce call.

## Done when

- Page titles and key numbers are bigger: `tests/gui/test_visual_refinements.py::test_page_titles_and_key_numbers_are_bigger`, `tests/unit/test_ui_design_tokens.py::test_the_type_scale_steps_down_from_the_page_title` and `::test_point_sizes_follow_the_window_font`.
- Supporting text reads at 13 px, the Load Advisor's included: `tests/gui/test_visual_refinements.py::test_supporting_text_is_13_px_on_the_advisor` and `::test_load_settings_read_at_supporting_size`.
- The Quick Load approval is two balanced columns under one execution sentence: `tests/gui/test_visual_refinements.py::test_the_approval_reads_in_two_balanced_columns` and the execution sentence in `tests/unit/test_ui_quick_load_view.py`.
- Red run: `red-run.md`. Screenshots at 1440x900 in `screenshots/`, with the approval before and after.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
