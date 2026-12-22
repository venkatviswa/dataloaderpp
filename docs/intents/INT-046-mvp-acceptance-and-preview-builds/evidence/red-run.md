# INT-046 red run

Dec 22, 2026, Linux, on build/0.1.0-foundation at 5abd2d0 with the new tests and no `packaging/` scripts or spec yet:

```
PYTHONPATH=. uv run --frozen pytest -q -p no:randomly --tb=line tests/unit/test_preview_spec.py tests/unit/test_preview_smoke.py tests/unit/test_preview_finish.py
ERROR tests/unit/test_preview_smoke.py - Failed: packaging script smoke_bundl...
ERROR tests/unit/test_preview_finish.py - Failed: packaging script finish_pre...
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!

PYTHONPATH=. uv run --frozen pytest -q -p no:randomly --tb=line tests/unit/test_preview_spec.py
/home/user/dlpp-repo/tests/unit/test_preview_spec.py:113: Failed: packaging/dataloaderpp.spec is missing
FAILED tests/unit/test_preview_spec.py::test_the_real_app_and_the_real_cli_are_built[win32]
FAILED tests/unit/test_preview_spec.py::test_the_real_app_and_the_real_cli_are_built[darwin]
FAILED tests/unit/test_preview_spec.py::test_the_entry_scripts_start_the_app_and_the_cli
FAILED tests/unit/test_preview_spec.py::test_package_files_and_version_metadata_ship[win32]
FAILED tests/unit/test_preview_spec.py::test_package_files_and_version_metadata_ship[darwin]
FAILED tests/unit/test_preview_spec.py::test_the_console_leaves_qt_and_the_ui_package_out
FAILED tests/unit/test_preview_spec.py::test_the_notices_ship_in_the_folder_when_generated
FAILED tests/unit/test_preview_spec.py::test_a_missing_notices_file_stops_the_build
FAILED tests/unit/test_preview_spec.py::test_one_folder_named_dataloaderpp[win32]
FAILED tests/unit/test_preview_spec.py::test_one_folder_named_dataloaderpp[darwin]
FAILED tests/unit/test_preview_spec.py::test_windows_programs_are_named_dataloader_plus_plus
FAILED tests/unit/test_preview_spec.py::test_macos_app_is_named_and_needs_macos_14
12 failed in 0.14s
```

Written after the code, so they could not fail first: `test_a_package_this_platform_skips_is_left_out_but_others_must_exist` (added when the first real notices run stopped on colorama, a Windows-only package) and `tests/unit/test_preview_workflow.py` (written once the workflow existed).

## Trial build on Linux

PyInstaller 6.22.3 from `uv.lock`, `DLPP_NOTICES` set, `packaging/dataloaderpp.spec`: one folder, 453 MB, built in 87 s. `python packaging/smoke_bundle.py --dist ...` on it:

```
"ok": true, "errors": [], "system": "Linux", "version": "dlpp 0.1.0.dev0",
"recipe": {"rows_in": 42, "rows_out": 37}, "window": {"returncode": 0}
```

Notices from the real runtime packages: 32 packages plus the Inter font and Lucide icons, every package with a license (colorama and pywin32-ctypes are Windows only and are not installed on Linux).

## Review fixes (Dec 22, /code-review medium)

Eight tests written before the fixes, each failing for the reason the review gave:

```text
E           subprocess.TimeoutExpired: Command '['<tmp>/DataLoaderPP', '--smoke']' timed out after 180 seconds
E       KeyError: 'table_id'
E       AssertionError: assert 'dlpp recipe run exited 3' in ['dlpp --json recipe exited 3', 'recipe: rows_out 37, expected 37']
E       AttributeError: module '_packaging_third_party_notices' has no attribute 'license_texts'
E       AttributeError: module '_packaging_third_party_notices' has no attribute 'license_texts'
E       assert 'refs/tags/' in "{'uses': 'actions/checkout@v7', 'with': {'persist-credentials': False}}\n{'uses': 'astral-sh/setup-uv@v10.3.2', 'with...aloaderpp-preview-${{ matrix.os }}', 'path': 'bu
E       assert 'findstr /B /C:"dlpp "' in "{'uses': 'actions/checkout@v7', 'with': {'persist-credentials': False}}\n{'uses': 'astral-sh/setup-uv@v10.3.2', 'with...aloaderpp-preview-${{ matrix.os }}', 
E           assert (1, 0, 0) == (1, 0, 0, 0)
FAILED tests/unit/test_preview_smoke.py::test_a_program_that_hangs_is_reported_not_raised
FAILED tests/unit/test_preview_smoke.py::test_an_import_with_no_table_is_reported_not_raised
FAILED tests/unit/test_preview_smoke.py::test_errors_name_the_command_and_both_row_counts
FAILED tests/unit/test_preview_finish.py::test_license_texts_come_from_the_package_metadata_only
FAILED tests/unit/test_preview_finish.py::test_a_license_not_in_utf8_or_missing_does_not_stop_the_notices
FAILED tests/unit/test_preview_workflow.py::test_a_tag_build_stops_when_the_tag_and_the_version_differ
FAILED tests/unit/test_preview_workflow.py::test_the_windows_console_check_needs_printed_output
FAILED tests/unit/test_preview_spec.py::test_a_short_version_still_gives_four_windows_version_numbers
```

After the fixes the 46 preview tests pass. The notices step was rerun on this machine against the real lockfile: 32 packages and 2 bundled assets, 36 license files, all from package metadata folders.
