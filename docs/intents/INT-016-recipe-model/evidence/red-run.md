# INT-016 red run

Tests written before the code, Dec 13, 2026, at 9b40bf8 plus the new tests: every new test file failed to import, as the intent's table expects.

```
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/security/test_recipe_state_has_no_values.py:15: in <module>
    from dataloaderpp.application.recipes import RecipeService
E   ModuleNotFoundError: No module named 'dataloaderpp.application.recipes'
=========================== short test summary info ============================
ERROR tests/unit/test_core_recipes.py
ERROR tests/unit/test_recipe_schema.py
ERROR tests/unit/test_recipes_engine.py
ERROR tests/unit/test_recipe_service.py
ERROR tests/unit/test_cli_exit_codes.py
ERROR tests/security/test_recipe_state_has_no_values.py
!!!!!!!!!!!!!!!!!!! Interrupted: 6 errors during collection !!!!!!!!!!!!!!!!!!!!
6 errors in 0.66s
```
