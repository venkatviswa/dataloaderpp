# INT-117 red run

Dec 19, 2026, before any change to src/: the new tests fail because nothing exports a mapping.

```
==================================== ERRORS ====================================
______________ ERROR collecting tests/unit/test_mapping_export.py ______________
E   ModuleNotFoundError: No module named 'dataloaderpp.engines.sdl_export'
__________ ERROR collecting tests/unit/test_mapping_from_workspace.py __________
E   ModuleNotFoundError: No module named 'dataloaderpp.engines.sdl_export'
ERROR tests/unit/test_mapping_export.py
ERROR tests/unit/test_mapping_from_workspace.py
```
