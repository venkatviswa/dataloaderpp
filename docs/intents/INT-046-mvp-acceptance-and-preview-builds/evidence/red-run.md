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
