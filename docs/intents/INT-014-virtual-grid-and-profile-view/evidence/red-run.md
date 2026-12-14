# Red run (INT-014)

Tests written before any code, run on 2026-12-14T18:20Z at 0c48480 plus the new tests:

```
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_data_view.py:17: in <module>
    from dataloaderpp.application.preview import TablePreview, preview_table
E   ModuleNotFoundError: No module named 'dataloaderpp.application.preview'
=========================== short test summary info ============================
ERROR tests/unit/test_core_preview.py
ERROR tests/unit/test_preview_engine.py
ERROR tests/unit/test_preview_service.py
ERROR tests/unit/test_ui_data_view.py
!!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
4 errors in 0.80s

tests/gui/conftest.py:15: in <module>
    from tests.gui.harness.services import FakeServices, open_fake_services
tests/gui/harness/services.py:14: in <module>
    from dataloaderpp.application.preview import PreviewService
E   ModuleNotFoundError: No module named 'dataloaderpp.application.preview'
```

Every new test fails because the preview contracts, engine, service, presenter and page do not exist yet; the GUI harness cannot load until offline_services has a preview service.
