# INT-081 red run

Tests written first, run before the code changed (Dec 16, 2026):

```
tests/unit/test_spike_smoke_bundle.py:108: AssertionError
=========================== short test summary info ============================
FAILED tests/unit/test_cli_stub.py::test_main_prints_the_welcome_and_returns_zero
FAILED tests/unit/test_spike_smoke_bundle.py::test_console_output_must_carry_the_welcome
FAILED tests/unit/test_spike_smoke_bundle.py::test_run_smoke_reports_both_runs_with_a_fake_runner
3 failed, 9 passed in 0.75s
=========================== short test summary info ============================
ERROR tests/unit/test_cli_main.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.69s
FAILED tests/unit/test_cli_offline.py::test_export_parquet_by_option_and_text_warning
1 failed, 62 deselected in 2.18s
=========================== short test summary info ============================
FAILED tests/unit/test_examples_tutorial.py::test_the_guide_quotes_the_same_commands_and_numbers
1 failed, 2 passed in 1.01s
```
