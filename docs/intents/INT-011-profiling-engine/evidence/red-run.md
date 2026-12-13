# INT-011 red run

Dec 13, 2026, cloud workspace, CPython 3.14.6. Tests written first, before any INT-011 module existed.

```text
uv run pytest tests/unit/test_core_profiling.py tests/unit/test_profiling_engine.py tests/unit/test_profile_service.py tests/unit/test_measure_profile.py tests/security/test_profile_holds_no_values.py -q
      1 !!!!!!!!!!!!!!!!!!! Interrupted: 4 errors during collection !!!!!!!!!!!!!!!!!!!!
      1 4 errors in 0.58s
      1 ==================================== ERRORS ====================================
      2 E   ModuleNotFoundError: No module named 'dataloaderpp.application.profiling'
      2 E   ModuleNotFoundError: No module named 'dataloaderpp.core.profiling'
      1 ERROR tests/security/test_profile_holds_no_values.py
      1 ERROR tests/unit/test_core_profiling.py
      1 ERROR tests/unit/test_profile_service.py
      1 ERROR tests/unit/test_profiling_engine.py
      1 _______ ERROR collecting tests/security/test_profile_holds_no_values.py ________
      1 _____________ ERROR collecting tests/unit/test_profile_service.py ______________
      1 _____________ ERROR collecting tests/unit/test_profiling_engine.py _____________
      1 ______________ ERROR collecting tests/unit/test_core_profiling.py ______________
```

The script test (`tests/unit/test_measure_profile.py`) failed at its fixture with "scripts/measure_profile.py is missing".
