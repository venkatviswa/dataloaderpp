# INT-073 gate run

Code in one commit: 97f2b0b. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,306 passed, 2 skipped, 5 deselected (14 new). mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 14 files changed, 0 out of scope. Secret scan from c500ff5: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md. This intent is about Windows and macOS, so the run there is what confirms it: the same checks at the same sizes on those runners' smaller screens.

No new library, no new icon file. No Salesforce call.

## Done when

- Every page is checked at the three supported sizes on every platform, with no skip for a small screen: `tests/gui/test_layout_sizes.py::test_the_work_pages_fit_every_supported_size`, `::test_jobs_fits_every_supported_size`, `::test_quick_load_fits_every_supported_size` (four skins each), and `tests/gui/test_ui_polish.py::test_the_work_pages_fit_1440_with_both_panes_open`, now hosted.
- The ignored Windows notice can't hide clipping: `::test_the_host_keeps_the_size_on_a_small_screen` (the window is a child, drawn at 1920x1080 inside an 800-wide host) and `::test_the_check_names_a_squeezed_button_and_one_past_the_edge`.
- Red run: `red-run.md`.

## CI

Cleared by Gate run 49791382967 on ff58990, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
