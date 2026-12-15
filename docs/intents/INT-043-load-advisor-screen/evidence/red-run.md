# INT-043 red run

Run on the base commit b1eac28 (before any INT-043 source change), Dec 15 2026 05:10 UTC, with the new tests copied into a clean checkout of the base.

```
$ pytest tests/unit/test_ui_advisor_view.py tests/gui/test_advisor_page.py
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.advisor_view'
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.advisor_page'
ERROR tests/unit/test_ui_advisor_view.py
ERROR tests/gui/test_advisor_page.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!

$ pytest tests/unit/test_core_advisor.py tests/unit/test_advisor_service.py
E       TypeError: advise() got an unexpected keyword argument 'snapshot'
E       TypeError: AdvisorService.__init__() got an unexpected keyword argument 'snapshot'
FAILED tests/unit/test_advisor_service.py::test_snapshot_advice_reads_cached_describes_and_no_limits
FAILED tests/unit/test_advisor_service.py::test_snapshot_names_objects_missing_from_the_cache
FAILED tests/unit/test_advisor_service.py::test_snapshot_without_describes_is_offline
FAILED tests/unit/test_core_advisor.py::test_snapshot_advice_uses_describes_and_says_limits_were_not_read
FAILED tests/unit/test_core_advisor.py::test_snapshot_and_limits_together_are_refused
FAILED tests/unit/test_core_advisor.py::test_snapshot_needs_describes_to_mean_anything
6 failed, 37 passed in 0.47s
```

The presenter and page tests fail at import: `ui.advisor_view` and `ui.advisor_page` do not exist. The six snapshot tests fail because neither `advise` nor `AdvisorService` knows a schema snapshot. `test_connected_still_fails_on_a_missing_describe` passes on the base, as it should: connected advice already refused a missing describe.

The snapshot tests were written before the code. The presenter and page tests were written alongside their modules, so their red run is the import failure above.
