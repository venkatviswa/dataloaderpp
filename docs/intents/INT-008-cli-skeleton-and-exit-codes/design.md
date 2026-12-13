# INT-008 design

## Problem

Scripts and CI jobs will depend on `dlpp`'s exit codes and JSON from its first command, and the CLI and desktop shell must read the same preferences without the CLI importing PySide6 (ADR-0017, CLI-17).

## Options considered

| Option | For | Against |
|---|---|---|
| Output format from `--json` only | Simplest | STO-04 asks for option, variable, file, default; no way to make JSON the default in CI |
| `--json/--text` plus `DLPP_CLI_OUTPUT` and `[cli] output` | Follows STO-04 end to end; first real use of `resolve_setting` | One more preference and variable to document |
| Preferences under a `config/` subfolder of `DLPP_DATA_DIR` | Mirrors platform split | The override is a test and portable-install switch; one folder is simpler |

## Chosen approach

`main()` resolves the output format before parsing: `--json` or `--text` (last wins), then `DLPP_CLI_OUTPUT`, then the file through the composition root, then text, and passes it to Typer as the context object. Every outcome maps to an ADR-0020 code in one place. Preferences are a frozen Pydantic model of five tables whose values are enums, bounded numbers, flags or base64 Qt blobs, so no key can hold a path, name, ID, URL or prose (STO-03); safety settings stay out until client policies exist (INT-006). The store writes through `tempfile.mkstemp` in the same folder, `fsync`, `chmod 600` and `Path.replace`. A damaged file is renamed `preferences.toml.bak-<UTC time>` (with `-2`, `-3` on a clash) and the notice names only the backup file. Settings name their variable as `DLPP_` + table + field, upper case.

## Interfaces

- `cli.main.main(argv: Sequence[str] | None = None, *, app: Typer | None = None, environ: Mapping[str, str] | None = None) -> int`; `cli.exit_codes.ExitCode`, `EXIT_FOR_ERROR`, `exit_code_for(error) -> ExitCode`; `cli.output.write_result`, `write_error`, `emit_result`.
- `core.preferences.Preferences` (with `with_setting(key, value) -> Preferences`), `SETTING_KEYS`, `environment_variable(key) -> str`, `resolve_setting(key, *, option, environ, preferences) -> ResolvedSetting(value, source)`, `InvalidSettingError` (code `setting_invalid`, exit 2).
- `infrastructure.preferences.PreferencesStore(path, *, now)` with `load() -> LoadedPreferences(preferences, notice, backup)`, `save(preferences)`, `reset() -> bool`; `preferences_path(environ) -> Path`.
- `bootstrap.build_cli_services(environ) -> CliServices(preferences)`.

## Risks and how the tests cover them

- A value leaks into a message: refusals of preferences and variables are tested with planted values. A secret leaks through an argument: the name walk and the runtime refusal.
- A crash corrupts the file: a failed replace keeps the old file and leaves no temp file.
- A damaged file blocks every run: corrupt, invalid, non-UTF-8, newer-schema and unopenable files all load defaults with a notice; the CLI test runs `dlpp` over one.
- A later key carries free text or a safety switch: schema tests fail on any free-text string field or safety-named key.
- A newer `schema_version` from a later release is set aside, not migrated; migrations come with the first schema change.
