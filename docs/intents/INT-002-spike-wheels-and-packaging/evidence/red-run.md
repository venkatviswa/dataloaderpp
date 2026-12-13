# INT-002 red run

Dec 13, 2026, cloud workspace, before any spike script or spec existed. Each of the 21 tests failed because its spike script or the spec was missing.

```text
E   Failed: spike script probe_wheels.py is missing
tests/unit/_spike.py:16: Failed: spike script probe_wheels.py is missing
E   Failed: spike script probe_wheels.py is missing
tests/unit/_spike.py:16: Failed: spike script probe_wheels.py is missing
E   Failed: spike script probe_wheels.py is missing
tests/unit/_spike.py:16: Failed: spike script probe_wheels.py is missing
E   Failed: spike script probe_wheels.py is missing
tests/unit/_spike.py:16: Failed: spike script probe_wheels.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spike script smoke_bundle.py is missing
tests/unit/_spike.py:16: Failed: spike script smoke_bundle.py is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
E   Failed: spikes/int002/dataloaderpp.spec is missing
tests/unit/test_spike_spec.py:61: Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_probe_wheels.py::test_report_lists_version_and_check_for_each_package - Failed: spike script probe_wheels.py is missing
FAILED tests/unit/test_spike_probe_wheels.py::test_missing_package_is_reported_and_others_still_run - Failed: spike script probe_wheels.py is missing
FAILED tests/unit/test_spike_probe_wheels.py::test_main_writes_report_and_exits_one_on_gap - Failed: spike script probe_wheels.py is missing
FAILED tests/unit/test_spike_probe_wheels.py::test_main_exits_zero_when_every_package_works - Failed: spike script probe_wheels.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_pe_subsystem_reads_console_and_windowed[True] - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_pe_subsystem_reads_console_and_windowed[False] - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_pe_subsystem_refuses_a_file_that_is_not_pe - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_finds_both_executables_in_the_windows_folder - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_finds_both_executables_inside_the_macos_app - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_missing_console_executable_is_named - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_console_output_must_carry_the_not_built_line - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_folder_size_counts_every_file - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_run_smoke_reports_both_runs_with_a_fake_runner - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_smoke_bundle.py::test_run_smoke_fails_when_window_writes_no_marker - Failed: spike script smoke_bundle.py is missing
FAILED tests/unit/test_spike_spec.py::test_two_executables_windowed_app_and_console_dlpp[win32] - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_two_executables_windowed_app_and_console_dlpp[darwin] - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_both_executables_are_collected_into_one_folder[win32] - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_both_executables_are_collected_into_one_folder[darwin] - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_macos_wraps_the_folder_in_one_app - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_windows_builds_no_app_bundle - Failed: spikes/int002/dataloaderpp.spec is missing
FAILED tests/unit/test_spike_spec.py::test_console_analysis_leaves_pyside6_out - Failed: spikes/int002/dataloaderpp.spec is missing
21 failed in 0.10s
```

## Second red run, after the first CI run

The first spike run (Actions run 49115587836) failed the probe on both targets: DuckDB 2.0.1 removed `Relation.fetchone()`, and keyring has no `__version__`. The tests were changed first to match, and failed:

```text
E   AssertionError: assert None == 'select=42'
E   AssertionError: assert 1 == 0
E   AttributeError: <module '_int002_probe_wheels' from '/home/user/dlpp-repo/spikes/int002/probe_wheels.py'> has no attribute '_distribution_version'
3 failed, 2 passed in 0.07s
```
