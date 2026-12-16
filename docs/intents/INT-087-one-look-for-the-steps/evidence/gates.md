# INT-087 gate run

Code in one commit: 045d357. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 045d357, passed 10 of 11 gates. Tests: 5,491 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. An earlier run on a mixed working tree caught one stale "Step 1: Import" name in `tests/gui/test_shell.py`, fixed in the commit.

Scope check: 20 files changed, 0 out of scope. Secret scan of 045d357: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file (Import's `file-text`, Load's `upload` and `folder-open` are already bundled Lucide icons). Synthetic data only. No Salesforce call.

## Checked by

- One bundled icon per step, the same on the rail, the strip and the page: `tests/gui/test_step_look.py::test_each_step_has_one_bundled_icon`, `::test_the_rail_uses_the_step_icon`, `::test_each_step_page_wears_the_step_icon`, `::test_the_load_page_wears_the_load_icon`.
- One name and tooltip, "Step N of 6" and what the step does: `::test_every_step_tooltip_names_its_place_and_what_it_does`, `::test_the_rail_says_the_same_as_the_strip`, `tests/gui/test_shell.py` (rail names).
- The strip: icons, numbers or checks, one here mark, pills in order that open their step: `::test_the_strip_shows_icons_numbers_and_one_here_mark`, `::test_the_strip_pills_sit_in_order_and_open_their_step`, `tests/gui/test_step_strip.py`.
- Home and Continue: `::test_home_quick_import_wears_the_import_icon`, `::test_continue_names_the_step_it_opens`.
- Red run: `red-run.md`. Import, Map and Home were drawn offscreen on Linux and looked right against the approved step-flow mockups; Venkat's look in his hand test is still to come.
