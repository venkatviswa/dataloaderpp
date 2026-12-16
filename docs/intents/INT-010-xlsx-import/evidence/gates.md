# INT-010 gate run

Code in one commit: 2f39c35. Cloud workspace, Linux x86_64, CPython 3.14.6, openpyxl 3.1.5, Polars 2.2.0, expat 2.8.1, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,394 passed, 2 skipped. mypy strict, ruff, import contracts and core branch coverage (core/imports.py 100%) green; engines/xlsx_import.py, engines/_names.py, application/imports, cli/commands/imports.py and cli/commands/sheets.py at 100%. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The engine and malicious-input tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows).

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-010 is listed in docs/delivery/ci-owed.md.

## Done when

- One sheet imports into two immutable `RAW_RESTRICTED` artifacts from the service and the CLI: `tests/unit/test_import_service.py` (XLSX cases), `tests/unit/test_cli_offline.py` (workbook cases, both suffixes, sheet by name and number, header off).
- Every value-to-text rule: `tests/unit/test_xlsx_engine.py` (27 `cell_text` cases plus the sheet-level cases); a formula reads as its saved value and a never-calculated one as empty.
- Hostile files refused with fixed texts: `tests/security/test_malicious_inputs.py` (not a zip, `.xls` and password-protected headers, a zip with no workbook, a zip bomb by declared size, 10,000 extra parts, an external entity, entity expansion, broken sheet XML); a macro part never reaches the table.
- `state.sqlite` holds no planted value, column name, sheet name or file name after two XLSX imports: `tests/security/test_import_state_has_no_values.py`.
- Linux CI: owed (docs/delivery/ci-owed.md).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] A number Excel stores as a number loses any leading zero it showed through a cell format; only text cells keep them. This is how the file stores the value; the design records it. A formula never calculated reads as empty; counting such cells is on the backlog.
- [Security] The terminal shows the sheet's name, as it shows column names (CLI-08 allows both); state and logs keep only its number. External entities fail as undefined, and entity expansion stops at expat's amplification limit; both are refused as `xlsx_invalid`.
- [Bugs] A sheet passes through memory once, as with CSV; the existing streaming line on the backlog covers both.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
