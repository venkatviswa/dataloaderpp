# INT-049 red run

Dec 22, 2026, Linux, `QT_QPA_PLATFORM=offscreen`.

## CLI-15: `tests/unit/test_cli_coverage.py`, before the table was added to docs/CLI_GUIDE.md

```
E       AssertionError: CLI_GUIDE.md has no section '## Every step from the command line'
FAILED tests/unit/test_cli_coverage.py::test_every_command_a_row_names_exists
FAILED tests/unit/test_cli_coverage.py::test_every_mvp_step_has_a_row - Asser...
FAILED tests/unit/test_cli_coverage.py::test_every_row_names_at_least_one_command
```

## GUI-06: `tests/gui/test_screenshots.py`, before any baseline was written

```
E           AssertionError: No baseline for screen-home-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
E           AssertionError: No baseline for screen-environments-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
E           AssertionError: No baseline for screen-data_grid-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
E           AssertionError: No baseline for screen-validate-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
E           AssertionError: No baseline for screen-load_approval-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
E           AssertionError: No baseline for screen-quick_load-standard. Run the test locally on Linux with QT_QPA_PLATFORM=offscreen and DLPP_UPDATE_BASELINES=1 to write one, then review it in a pull request.
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[home]
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[environments]
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[data_grid]
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[validate]
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[load_approval]
FAILED tests/gui/test_screenshots.py::test_screen_matches_its_baselines[quick_load]
6 failed, 1 passed in 15.36s
```

(At that point each test covered both skins and stopped at the first; the test was then split into one case per screen and skin, so 12 baselines.)

## AC-39: `tests/unit/test_headless_cli_journey.py`

Written against commands that already exist, so it could not fail first. It did fail while it was being written, each time on the test's own assumptions, not on the app: the fake org was a sandbox, so the developer environment refused it with exit 12 (`org_type_mismatch`); `validate` needed `--kind mapping`; a confirm-org that doesn't match is exit 3 (`binding_not_confirmed`), not 12; and a second run of a used approval is exit 14 (`approval_used`). Each matches the CLI guide's table of exit codes.
