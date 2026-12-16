# INT-080 gate run

Code in one commit: 55dbf2d. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,367 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 24 files changed, 0 out of scope. Secret scan from ae620ea: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file (the step numbers are drawn as text on the existing icons). No Salesforce call.

## Checked by

- Rail order, Privacy hidden, step names and numbers, tools not steps, no built page "still coming": `tests/gui/test_step_strip.py::test_the_rail_runs_home_then_the_six_steps_then_the_tools`, `::test_mask_is_hidden_until_it_is_built`, `::test_each_step_on_the_rail_has_the_strip_name_and_number`, `::test_each_step_on_the_rail_shows_its_number`, `::test_the_tools_say_they_are_not_steps`, `::test_no_built_page_says_it_is_still_coming`; `tests/gui/test_rail.py`, `tests/gui/test_shell.py::test_navigation_rail_names_every_page_and_privacy_is_hidden`.
- Step strip on step pages, marks the page, follows the workspace, opens a step by click and keyboard, hides with no workspace: `tests/gui/test_step_strip.py::test_the_strip_shows_on_the_steps_and_marks_the_page`, `::test_the_strip_shows_the_open_workspace_progress`, `::test_pressing_a_step_on_the_strip_opens_its_page`, `::test_the_strip_takes_the_keyboard`, `::test_the_strip_hides_with_no_workspace_open`.
- Import and Load titles: `::test_the_import_page_is_titled_import`, `::test_the_load_page_is_titled_load`.
- Home's steps end with Load and match the strip: `tests/unit/test_ui_home_view.py`.
- Red run: `red-run.md`. Screenshots at 1440x900 in `screenshots/` (Home, Import, Prepare in Standard and Dark, Map, Load).

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
