# INT-035 red run

Tests and fixtures were written before any code (commit 411c07a holds the intent only). Run on Dec 13, 2026:

```text
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_routing_service.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_routing_service.py:10: in <module>
    from dataloaderpp.application.routing import Assessment, RoutingService
E   ModuleNotFoundError: No module named 'dataloaderpp.application.routing'
=========================== short test summary info ============================
ERROR tests/unit/test_core_routing.py
ERROR tests/unit/test_limits_client.py
ERROR tests/unit/test_routing_service.py
!!!!!!!!!!!!!!!!!!! Interrupted: 3 errors during collection !!!!!!!!!!!!!!!!!!!!
3 errors in 0.20s
```

All three new test modules fail to import: `dataloaderpp.core.routing`, `dataloaderpp.connectors.salesforce.limits` and `dataloaderpp.application.routing` do not exist yet.
