# INT-029 gate run

Code in one commit: d970816. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,099 passed, 2 skipped (136 new). mypy strict, ruff, import contracts, core branch coverage and the secret scan green; `core/mapping_import.py`, `engines/sdl_import.py`, `engines/mapping_sheet.py` and `cli/commands/mapping.py` are at 100% in the new tests. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. Scope check: 13 files changed, none outside the list.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-029 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific, though the CLI's no-overwrite write uses a hard link, which the Windows run should confirm.

## Done when

- Both formats import to a valid mapping file; every problem code has a test: `test_the_data_loader_import_sample`, `test_the_export_direction_reads_the_reverse`, `test_the_result_is_a_valid_mapping_file`, `test_the_template_sheet`; codes in `test_problem_lines_are_left_out`, `test_export_direction_problems`, `test_unresolved_relationships_are_reported`, `test_constants_are_not_for_delete` (both files) and `test_problem_rows_are_left_out`.
- Rows for other objects skipped and counted; formulas read as values; macros never run: `test_rows_for_other_objects_are_skipped_and_counted`, `test_formulas_are_read_as_their_saved_values`; the workbook goes through INT-010's reader (read-only, values only, no VBA kept).
- `dlpp mapping import` writes the file and reports codes and line numbers only: `tests/unit/test_cli_mapping_import.py`, `tests/security/test_mapping_import_keeps_no_values.py`.
- Red run: `red-run.md` (4 modules missing, 14 of 15 CLI tests failing).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Where Java's properties reader and a person would read a line differently, the line is reported instead of read either way (an unescaped space inside a key, a continued line, an unknown escape). Two readings differ from Java on purpose and are documented in the module: the separator is the first unescaped `=` before any `:`, and a quoted constant runs to its closing quote.
- [Spec] Sheet cells are trimmed, constants included; an `.sdl` constant keeps its text between the quotes exactly, since Data Loader users escape spaces deliberately.
- [Spec] The CLI has no describe until INT-032, so relationship targets in an `.sdl` file are reported there for now; the engine resolves them when given one.
- [Bugs] Duplicate targets are kept for `check_mapping` to report, like any other mapping file.
- [Security] Problems are a code and a line number; the log holds counts; the mapping goes only to `--out`, written through a partial file and a hard link so an existing file is never replaced.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
