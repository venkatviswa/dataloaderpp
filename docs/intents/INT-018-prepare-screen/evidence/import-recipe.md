# Import recipe (INT-018 addition, Dec 14)

Pinned to commit 28088f3. Synthetic recipes only, written in the tests. No Salesforce call and no network.

## Red run (before the code)

`uv run pytest tests/unit/test_ui_prepare_view.py tests/gui/test_prepare_page.py`, with the new tests and the old code:

```
FAILED tests/unit/test_ui_prepare_view.py::test_an_imported_recipe_is_checked_saved_and_opened
FAILED tests/unit/test_ui_prepare_view.py::test_importing_needs_an_open_workspace
FAILED tests/unit/test_ui_prepare_view.py::test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved[not json-Recipe failed validation]
FAILED tests/unit/test_ui_prepare_view.py::test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved[[1, 2]-Recipe failed validation]
FAILED tests/unit/test_ui_prepare_view.py::test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved[raw2-Recipe failed validation]
FAILED tests/unit/test_ui_prepare_view.py::test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved[raw3-Recipe failed validation]
FAILED tests/unit/test_ui_prepare_view.py::test_a_file_that_is_not_a_usable_recipe_is_refused_and_nothing_is_saved[raw4-at most]
FAILED tests/unit/test_ui_prepare_view.py::test_importing_the_same_recipe_again_opens_the_saved_one
FAILED tests/unit/test_ui_prepare_view.py::test_a_different_recipe_with_the_same_name_is_kept_beside_it
FAILED tests/gui/test_prepare_page.py::test_import_recipe_loads_a_shared_file
10 failed, 27 passed in 3.08s
```

## Gate (after the code)

`bash scripts/check.sh`: 10 of 11 gates pass. Tests: 3,495 passed, 2 skipped, 1 deselected (the benchmark). The dependency audit fails because api.osv.dev refuses the request from this workspace, as for every intent since Dec 13.

## Review

- The file is read with at most 1 MB + 1 byte, so an oversize file is refused without reading it all.
- `parse_recipe` is the only parser; the step types, the reserved `__dlpp_` names and the schema version are checked exactly as `dlpp validate` checks them.
- Error messages come from the parser and name the problem, never a value from the file.
- A name clash never overwrites a saved recipe.
