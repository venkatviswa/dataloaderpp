# INT-044 part 2 gate run

Code in one commit: bc343a9. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,172 passed, 2 skipped, 5 deselected (25 new: 14 presenter tests, 11 page tests). mypy strict (217 source files), ruff, import contracts (7 kept), core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

One page test failed once in an earlier full run (`test_the_file_and_mapping_steps`): the worker thread had ended but its result had not reached the page yet. The page now counts a step as running until its result is handled, and `wait()` delivers it; the page tests then passed repeatedly, also with the CPU kept busy.

Scope check: 51 files changed, 0 out of scope. Secret scan from 63c2226: 0 findings.

GitHub Actions: not run for this commit (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library. No Salesforce call: the window's check uses the saved sign-in only when a person runs it; tests use fakes.

## Done when (part 2)

- The page matches mockup 10 in the Dec 15 standard: `evidence/screenshots/` (four skins, three sizes, plus mapping, check, ready, production and strict states); `tests/gui/test_quick_load_page.py::test_the_title_row_and_the_one_primary`.
- The five steps: `tests/unit/test_ui_quick_load_view.py::test_five_steps_end_in_a_job_handed_to_the_runner`, `tests/gui/test_quick_load_page.py::test_the_file_and_mapping_steps`, `::test_the_check_shows_tiles_and_advice`; the window: `::test_the_window_builds_the_page_and_the_context_steps_aside`.
- The typed code bound to the plan, Run under it: `tests/unit/test_ui_quick_load_view.py::test_a_wrong_phrase_is_refused_and_starts_nothing`, `tests/gui/test_quick_load_page.py::test_the_approval_screen_and_the_typed_code`.
- A step back voids the plan and the code: `tests/unit/test_ui_quick_load_view.py::test_going_back_past_the_check_voids_the_plan`, `tests/gui/test_quick_load_page.py::test_back_from_the_approval_clears_the_code`.
- Production and strict banners in words: `tests/unit/test_ui_quick_load_view.py::test_production_and_strict_privacy_are_their_own_blocked_states`, `tests/gui/test_quick_load_page.py::test_production_and_strict_show_their_own_banners`.
- The tree doesn't retarget a set load (ENV-08): `tests/unit/test_ui_quick_load_view.py::test_the_tree_never_retargets_an_open_load`, `tests/gui/test_quick_load_page.py::test_the_tree_note_says_the_load_stays`.
- No runner, no Run: `tests/unit/test_ui_quick_load_view.py::test_without_a_runner_run_stays_off_and_nothing_is_approved`, `tests/gui/test_quick_load_page.py::test_without_a_runner_run_shows_its_reason`.
- Red run: `red-run-part2.md`.
