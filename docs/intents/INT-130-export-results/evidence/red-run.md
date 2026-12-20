# INT-130 red run

Dec 20, 2026, at local commit 6683317. The new and changed tests were written first. With the source changes set aside (`git stash push -u -- src/`), they were run against that commit's source.

The two new files stopped at collection, because the modules they import did not exist yet:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly \
  tests/unit/test_result_export.py tests/security/test_result_export_no_values.py

E   ModuleNotFoundError: No module named 'dataloaderpp.engines.result_export'
E   ImportError: cannot import name 'ResultExport' from 'dataloaderpp.application.jobs'
ERROR tests/unit/test_result_export.py
ERROR tests/security/test_result_export_no_values.py
```

The CLI and Jobs page cases failed on what was missing:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly \
  tests/unit/test_cli_jobs.py tests/unit/test_cli_bulk_errors.py tests/gui/test_jobs_page.py

E   AssertionError: {"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'export'."}
E   assert <ExitCode.USAGE: 2> == <ExitCode.REFUSED: 3>                     (4 cases)
E   assert <ExitCode.USAGE: 2> == 0                                         (3 cases)
E   ImportError: cannot import name 'SAVE_NOTE' from 'dataloaderpp.ui.jobs_view'
E   ModuleNotFoundError: No module named 'dataloaderpp.core.result_export'  (3 cases)
E   ImportError: cannot import name 'ResultExport' from 'dataloaderpp.application.jobs'  (3 cases)
14 failed, 34 passed in 8.44s
```

The 14 failures are the 5 `dlpp job export` cases in `test_cli_jobs.py`, the 2 in `test_cli_bulk_errors.py` and the 7 Jobs page cases. With the source back, all 76 new and changed cases pass.

Fixes to my own new tests after the code existed, none changing what the code must do:

- openpyxl's read-only reader drops empty cells at the end of a row, so the test helper pads each row to the header's width before comparing it with the CSV.
- The no-results case first deleted a file the reconciliation didn't need; it now uses a job whose answer was lost before any result came back.
- The button order check read positions before the page was laid out (every button at x = 0); it now shows the page first.
- The workbook memory case used 100,000 rows and took 25 seconds; it now writes 5,000 rows in 12 batches with a smaller cell budget, which tests the same batching.
