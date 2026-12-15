# INT-056 red run

Run on the base commit ba2819e (before any INT-056 source change), Dec 15 2026, with the new and changed tests copied into a clean checkout of the base.

```
$ pytest tests/gui/test_data_explorer.py tests/unit/test_ui_design_tokens.py tests/unit/test_ui_data_view.py
ERROR tests/gui/test_data_explorer.py
ERROR tests/unit/test_ui_design_tokens.py
ERROR tests/unit/test_ui_data_view.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.37s
```

All three fail at import: `dataloaderpp.ui.design`, `dataloaderpp.ui.grid` and `ColumnKind` in `ui.data_view` do not exist on the base. The token and presenter tests were written before their code; the page tests were written alongside the page, so their red run is the import failure above.
