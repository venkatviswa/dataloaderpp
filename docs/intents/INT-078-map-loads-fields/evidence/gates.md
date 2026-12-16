# INT-078 gate run

Code in one commit: 457fdfd. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,339 passed, 2 skipped, 5 deselected. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 18 files changed, 0 out of scope. Secret scan from 71ec659: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md.

No new library, no new icon file (Load fields uses the bundled `download` icon). No Salesforce call: the tests use a fake org behind the target port.

## Done when

- Load fields fetches only what is missing, through one signed-in session, then reads the cache: `tests/unit/test_mapping_view.py::test_load_fields_fetches_the_object_and_its_list_then_reads_the_cache`, `::test_load_fields_with_no_object_lists_the_objects` and `::test_load_fields_fetches_only_what_is_missing`.
- It needs an environment and a binding, and a failure leaves the page as it was: `::test_load_fields_needs_an_environment_and_a_binding`, `::test_a_failed_load_leaves_the_page_as_it_was` and `tests/gui/test_map_load_fields.py::test_a_failed_load_is_reported_and_can_be_tried_again`.
- The target line never tells a signed-in user to sign in, and an unbound environment says to verify it: `tests/unit/test_mapping_view.py::test_an_uncached_object_offers_load_fields` and `::test_no_environment_bound_says_to_verify_it`.
- The button sits on the title row, shows only with an environment, runs off the window thread and fills the object list and fields: `tests/gui/test_map_load_fields.py::test_load_fields_sits_on_the_title_row`, `::test_without_an_environment_the_button_is_hidden`, `::test_the_fetch_runs_off_the_window_thread` and `::test_load_fields_fills_the_object_list_and_the_fields`.
- Red run: `red-run.md`. Screenshots at 1440x900 in `screenshots/`, before and after Load fields.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
