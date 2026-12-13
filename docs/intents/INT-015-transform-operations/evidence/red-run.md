# INT-015 red run

Dec 13, 2026, cloud workspace, CPython 3.14.6, at HEAD 9981085 (intent written, no INT-015 module yet). Tests written first.

```text
uv run pytest tests/unit/test_core_transforms.py tests/unit/test_transforms_engine.py tests/unit/test_transforms_properties.py tests/unit/test_transform_service.py tests/security/test_transform_state_has_no_values.py tests/unit/test_cli_exit_codes.py -q
E   ImportError: cannot import name 'transforms' from 'dataloaderpp.core'
ERROR tests/unit/test_core_transforms.py
ERROR tests/unit/test_transforms_engine.py
ERROR tests/unit/test_transforms_properties.py
ERROR tests/unit/test_transform_service.py
ERROR tests/security/test_transform_state_has_no_values.py
ERROR tests/unit/test_cli_exit_codes.py
!!!!!!!!!!!!!!!!!!! Interrupted: 6 errors during collection !!!!!!!!!!!!!!!!!!!!
6 errors in 0.74s
```

After the code, the chained-run service test failed once more for a reason the plan missed: the profiler's blank check took only text, and a cast leaves an integer column (`Binder Error: No function matches ... 'trim(BIGINT)'`). The profiler now reads columns as text; see Departures.
