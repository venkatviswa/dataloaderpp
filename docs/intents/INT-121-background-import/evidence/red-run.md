# INT-121 red run

Dec 19, 2026. `tests/unit/test_import_cancel.py` and `tests/gui/test_background_import.py` were written first and run against the source as it stood after INT-120, when every import read on the window's thread under a wait cursor.

The unit file stopped at collection, because no import could be cancelled:

```
E   ImportError: cannot import name 'ImportCancelledError' from 'dataloaderpp.core.imports'
ERROR tests/unit/test_import_cancel.py
```

The GUI file failed in every test: no bar, no `importing` state, and a second pick ran a second import at once.

```
E       assert (None is not None)
tests/gui/test_background_import.py:56: AssertionError
E       AttributeError: 'MainWindow' object has no attribute 'importing'
E       AssertionError: assert 'Another acti...as this name.' == 'An import is...cel it first.'
FAILED tests/gui/test_background_import.py::test_the_bar_is_hidden_while_nothing_is_read
FAILED tests/gui/test_background_import.py::test_quick_import_reads_on_the_worker_and_the_window_answers
FAILED tests/gui/test_background_import.py::test_cancel_leaves_no_workspace_behind
FAILED tests/gui/test_background_import.py::test_cancel_on_replace_keeps_the_old_table_current
FAILED tests/gui/test_background_import.py::test_a_second_import_waits_for_the_first
FAILED tests/gui/test_background_import.py::test_a_read_error_comes_back_to_the_status_bar
6 failed in 36.91s
```

The quick-import test held the window for the whole read: the call returned only after the held read let go, which is the freeze this intent removes.

After the change, the existing GUI tests that import through the window (in seven files) were given `wait_for_import` (in `tests/gui/conftest.py`), because the import now ends after the call returns. `tests/unit/test_cli_exit_codes.py` then asked for an exit code for the new `import_cancelled` error, which got the refused code.
