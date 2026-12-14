# INT-018 red run (Dec 14, 2026, before the code)

Command: `uv run --frozen pytest -q` over the seven new or changed test files, on the start commit 38001b9 plus the tests.

```
    from dataloaderpp.engines.recipes import apply_recipe, preview_step
E   ImportError: cannot import name 'preview_step' from 'dataloaderpp.engines.recipes' (/home/user/dlpp-repo/src/dataloaderpp/engines/recipes.py)
_____________ ERROR collecting tests/unit/test_ui_prepare_view.py ______________
ImportError while importing test module '/home/user/dlpp-repo/tests/unit/test_ui_prepare_view.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_ui_prepare_view.py:16: in <module>
    from dataloaderpp.core.prepare import ConflictGroup, StepDiff
E   ModuleNotFoundError: No module named 'dataloaderpp.core.prepare'
_______________ ERROR collecting tests/gui/test_prepare_page.py ________________
ImportError while importing test module '/home/user/dlpp-repo/tests/gui/test_prepare_page.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/root/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/lib/python3.14/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/gui/test_prepare_page.py:28: in <module>
    from dataloaderpp.core.prepare import DiffRow, StepDiff
E   ModuleNotFoundError: No module named 'dataloaderpp.core.prepare'
=========================== short test summary info ============================
ERROR tests/unit/test_core_prepare.py
ERROR tests/unit/test_transforms_dedupe_picks.py
ERROR tests/unit/test_recipe_engine_prepare.py
ERROR tests/unit/test_ui_prepare_view.py
ERROR tests/gui/test_prepare_page.py
!!!!!!!!!!!!!!!!!!! Interrupted: 5 errors during collection !!!!!!!!!!!!!!!!!!!!
5 errors in 0.39s

--- core recipes and service tests run on their own ---
E           dataloaderpp.core.errors.ContractError: Recipe failed validation: 1 problem(s) at steps.0.trim.<extra>.
E           dataloaderpp.core.errors.ContractError: _StepModel failed validation: 1 problem(s) at step.trim.<extra>.
E           dataloaderpp.core.errors.ContractError: Recipe failed validation: 2 problem(s) at steps.0.map_values.<extra>, steps.1.deduplicate_exact.<extra>.
FAILED tests/unit/test_core_recipes.py::test_a_step_is_on_unless_switched_off_and_the_file_says_so_only_when_off
FAILED tests/unit/test_core_recipes.py::test_switching_on_is_the_same_recipe_and_hash
FAILED tests/unit/test_core_recipes.py::test_the_operation_of_a_step_leaves_out_on_and_off
FAILED tests/unit/test_core_recipes.py::test_hand_picked_survivors_are_written_only_when_set
FAILED tests/unit/test_recipe_service_preview.py::test_preview_shows_one_step_and_stores_nothing
FAILED tests/unit/test_recipe_service_preview.py::test_conflict_groups_for_a_duplicate_step
FAILED tests/unit/test_recipe_service_preview.py::test_conflict_groups_of_a_step_that_is_not_a_duplicate_step_is_empty
FAILED tests/unit/test_recipe_service_preview.py::test_a_run_skips_off_steps_and_stores_their_quarantine_by_step
FAILED tests/unit/test_recipe_service_preview.py::test_another_clients_workspace_is_refused
FAILED tests/unit/test_recipe_service_preview.py::test_a_source_is_not_a_table
FAILED tests/unit/test_recipe_service_preview.py::test_logs_hold_ids_and_counts_only
11 failed, 37 passed in 1.75s
```
