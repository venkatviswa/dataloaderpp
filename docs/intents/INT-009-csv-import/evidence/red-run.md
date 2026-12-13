# INT-009 red run

Dec 13, 2026, cloud workspace, CPython 3.14.6. Tests written first.

Red run before the change, at HEAD 00d7268 (four modules missing):

```text
uv run pytest tests/unit/test_core_imports.py tests/unit/test_csv_engine.py tests/unit/test_import_service.py tests/security/test_import_state_has_no_values.py -q
      1 !!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
      1 4 errors in 0.46s
      2 E   ModuleNotFoundError: No module named 'dataloaderpp.application.imports'
      2 E   ModuleNotFoundError: No module named 'dataloaderpp.core.imports'
      1 ERROR tests/security/test_import_state_has_no_values.py
      1 ERROR tests/unit/test_core_imports.py
      1 ERROR tests/unit/test_csv_engine.py
      1 ERROR tests/unit/test_import_service.py
```

During the build one engine test stayed red after the first pass: an unterminated quote made DuckDB's sniffer fail with a message about encoding and no line number (`test_malformed_lines_refuse_the_import`, unterminated-quote case, expected `CsvMalformedError` at line 3, got `CsvEncodingError`). Reading the header in Python and turning the sniffer off fixed it.
