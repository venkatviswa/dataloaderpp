# INT-025 red run

Tests written before the code, Dec 15, 2026, at a200ebf plus the new tests. No stubs.

Run 1, over the six new test files: every module fails to import, because `core/soql.py`, `connectors/salesforce/soql.py`, `application/soql`, `ui/query_view.py` and `ui/query_page.py` don't exist yet and the shell has no `RAIL_ICON_SIZE`:

```
tests/gui/test_rail.py:16: in <module>
    from dataloaderpp.ui.shell import NAV_PAGES, RAIL_ICON_SIZE, RAIL_WIDTH, MainWindow
E   ImportError: cannot import name 'RAIL_ICON_SIZE' from 'dataloaderpp.ui.shell'
=========================== short test summary info ============================
ERROR tests/unit/test_core_soql.py
ERROR tests/unit/test_soql_reader.py
ERROR tests/unit/test_soql_workbench.py
ERROR tests/security/test_soql_keeps_no_literals.py
ERROR tests/gui/test_query_page.py
ERROR tests/gui/test_rail.py
!!!!!!!!!!!!!!!!!!! Interrupted: 6 errors during collection !!!!!!!!!!!!!!!!!!!!
6 errors in 0.62s
```

`tests/unit/test_ui_query_view.py` and the shell test in `test_query_page.py` were added while building the page, and the old rail assertion in `tests/gui/test_shell.py` was changed to read accessible names (see the intent's Departures).
