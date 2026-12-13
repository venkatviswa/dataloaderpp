# INT-008 red run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026. Also saved in `.task-notes/INT-008-red.md` and `.task-notes/INT-008-part2-red.md`.

## Part 1, before any code in `cli/exit_codes.py` and the new `main()`

```
uv run pytest tests/unit/test_cli_exit_codes.py tests/unit/test_cli_main.py tests/security/test_no_secret_arguments.py -q
E   ModuleNotFoundError: No module named 'dataloaderpp.cli.exit_codes'
E   ModuleNotFoundError: No module named 'dataloaderpp.cli.exit_codes'
E   ModuleNotFoundError: No module named 'dataloaderpp.cli.exit_codes'
ERROR tests/unit/test_cli_exit_codes.py
ERROR tests/unit/test_cli_main.py
ERROR tests/security/test_no_secret_arguments.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
```

## Part 2, before `core/preferences.py`, the store and the output-format precedence

```
uv run pytest tests/unit/test_core_preferences.py tests/unit/test_preferences_store.py tests/unit/test_cli_exit_codes.py tests/unit/test_cli_main.py -q
E   ModuleNotFoundError: No module named 'dataloaderpp.core.preferences'
E   ImportError: cannot import name 'preferences' from 'dataloaderpp.core'
ERROR tests/unit/test_core_preferences.py
ERROR tests/unit/test_preferences_store.py
ERROR tests/unit/test_cli_exit_codes.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!

uv run pytest tests/unit/test_cli_main.py -q
FAILED tests/unit/test_cli_main.py::test_environment_variable_turns_on_json
FAILED tests/unit/test_cli_main.py::test_preferences_file_turns_on_json
FAILED tests/unit/test_cli_main.py::test_text_option_beats_environment_and_file
FAILED tests/unit/test_cli_main.py::test_bad_environment_value_is_a_usage_error_without_the_value
FAILED tests/unit/test_cli_main.py::test_corrupt_preferences_are_set_aside_and_the_run_goes_on
5 failed, 16 passed in 0.45s
```

Each failure is the expected one: the module under test did not exist, or the CLI ignored `DLPP_CLI_OUTPUT`, `preferences.toml` and `--text`.

## Failures found while building

- Typer 0.29 bundles its own Click, so catching `click.UsageError` caught nothing; `main()` now catches `typer.TyperException` and `typer.Abort`, and reads the code Typer returns for `typer.Exit`.
- Building a validator from a field with no constraints failed (`Annotated` needs at least one annotation); `FieldInfo.rebuild_annotation()` replaced it.
- Two store cases were added after the first green run: an unopenable file and a corrupt file that cannot be renamed now load defaults with a notice and leave the file as it is, instead of crashing the CLI.
