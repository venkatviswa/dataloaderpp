# INT-067 gate run

Code in one commit: 238497e. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,177 passed, 2 skipped, 5 deselected (5 new). mypy strict on Linux, and also with `--platform win32` and `--platform darwin` on the source, all clean. ruff, import contracts, core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Scope check: 17 files changed, 0 out of scope. Secret scan from a3aefc6: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). The last box of the intent, the Gate green on Windows x64 and macOS arm64, waits on that run. On Windows the stack overflow stopped the test run early, so tests after it may still fail there; those get fixed under this intent. Listed on docs/delivery/ci-owed.md.

No new library. No Salesforce call.

## Done when

- A Parquet file wider than DuckDB's expression limit imports: `tests/unit/test_parquet_engine.py::test_a_file_wider_than_the_expression_limit_imports` (1,200 columns), and its size still counts every column: `::test_the_text_size_still_counts_every_column_of_a_wide_file`.
- mypy on Windows: `uv run --frozen mypy --platform win32 src` clean.
- Tab reaches every control with macOS-style focus: `tests/gui/test_platform_focus.py::test_the_app_tabs_to_every_control`, `::test_a_drop_down_with_tab_focus_only_is_reachable`.
- A drag lands on a field below the fold: `tests/gui/test_mapping_connect.py::test_a_field_below_the_fold_can_take_a_drag`.
- The 1,440 fit check runs only where the screen holds 1,440 pixels: `tests/gui/test_ui_polish.py`.
- Still open: the Gate green on Windows x64 and macOS arm64 in CI.
- Red run: `red-run.md`.

## First CI run (Gate run 49622937534 on eadb0f1, Dec 15)

- Linux full gate, Linux headless and macOS full gate: green. The macOS fixes held.
- Windows headless: 6 failed, 4,772 passed. All six were `scripts/measure_scale.py` calling `os.wait4`, which Windows lacks; four of them were the benchmark sizes, which the headless job should not run.
- Windows full gate: 18 failed, 5,143 passed. Two were `os.wait4`; 15 were GUI tests failed by Qt's notice that Windows fitted a window to the runner's 1,024-pixel screen; one was the drop-down no-shadow flag, which PySide6 on Windows reads back without its highest bits. The wide-Parquet crash and the mypy error are gone, and the dependency audit passed.

Fixed in 56e04e8; local gate run again after it (see below).

Local gate after these fixes (Linux, Dec 15): 10 of 11 green, 5,177 passed, 2 skipped, 5 deselected; the dependency audit is blocked here and passed on Windows in CI.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
