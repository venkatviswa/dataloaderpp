# INT-033 red run

Tests written before the code, Dec 13, 2026, at 4ff3415 plus the new tests. Run: `uv run pytest tests/unit/test_core_plans.py tests/unit/test_plan_store.py tests/unit/test_plan_service.py tests/security/test_write_requires_approval.py tests/security/test_production_read_only.py tests/unit/test_core_models.py tests/unit/test_workspace_store.py`, then the last two files alone.

Result: the 5 new test modules failed to import (`ModuleNotFoundError: dataloaderpp.core.plans`); in `test_core_models.py`, 13 tests failed because `ExecutionPlan` had no `mapping_sha256` field.

Changes after the red run, none changing what a test means: the log test calls `configure_logging` with its real signature; the change-voids-approval test builds the transform step through a `TypeAdapter`; one assertion that every typed shortcut is refused was simplified; `test_workspace_store.py`'s version-4 rebuild drops the two new tables (it rebuilt an old schema by dropping every later table); a test was added for an unreadable plan row.

```
ERROR tests/unit/test_core_plans.py
ERROR tests/unit/test_plan_store.py
ERROR tests/unit/test_plan_service.py
ERROR tests/security/test_write_requires_approval.py
ERROR tests/security/test_production_read_only.py
!!!!!!!!!!!!!!!!!!! Interrupted: 5 errors during collection !!!!!!!!!!!!!!!!!!!!

FAILED tests/unit/test_core_models.py::test_approval_does_not_cover_a_changed_plan
FAILED tests/unit/test_core_models.py::test_approval_does_not_cover_another_plan_with_the_same_hash
FAILED tests/unit/test_core_models.py::test_missing_approval_is_refused - pyd...
13 failed, 164 passed
```
