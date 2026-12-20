# INT-123 red run

Dec 20, 2026, at local commit 7fb716c, before any source change. The new and changed tests were written first and run against that source:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly \
  tests/unit/test_core_soql.py tests/unit/test_core_bulk_query.py \
  tests/unit/test_bulk_query_service.py tests/unit/test_ui_query_view.py \
  tests/unit/test_query_page_size.py tests/unit/test_cli_query.py
```

Four files stopped at collection, because the names they import did not exist yet:

```
E   ImportError: cannot import name 'SoqlBulkUnsupportedError' from 'dataloaderpp.core.soql'
ERROR tests/unit/test_core_soql.py
ERROR tests/unit/test_bulk_query_service.py
E   ImportError: cannot import name 'QueryProgress' from 'dataloaderpp.application.bulk_query.service'
ERROR tests/unit/test_ui_query_view.py
E   ImportError: cannot import name 'QUERY_PAGE_BYTES' from 'dataloaderpp.core.bulk_query'
ERROR tests/unit/test_query_page_size.py
```

The new cases in `test_core_bulk_query.py` failed on missing names:

```
E       AttributeError: module 'dataloaderpp.core.bulk_query' has no attribute 'chunking_hint'
E       AttributeError: 'QueryJob' object has no attribute 'pk_chunking'
E       AttributeError: module 'dataloaderpp.core.bulk_query' has no attribute 'QUERY_PAGE_BYTES'
```

Every `test_cli_query.py` case failed, because there was no command:

```
{"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'query'."}
10 failed, 17 passed, 4 errors in 17.67s
```

Three fixes to my own new CLI tests came after the command existed, and changed no expectation of the command: the plain-run test reads the kept table back with `dlpp profile` (`dlpp workspace show` lists no tables), the capped test's fake now sends 50,001 rows so the cap is really reached, and the error assertions read the JSON error document's real shape (`error` is the code, `message` the words).

`tests/gui/test_query_bulk.py` was added after the page was wired, to drive the flow through real widgets; it has no red run of its own. The existing cases in `test_bulk_query_client.py` and `test_bulk_query_service.py`, and all of `tests/security`, are unchanged.
