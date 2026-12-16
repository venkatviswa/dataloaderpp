# INT-078 red run

The new and changed tests ran against the source before the change (Dec 16). Every Load fields test failed because the presenter had no `can_load_fields` or `load_fields` and the page had no button; the two target-line tests failed on the old words that told a signed-in user to sign in.

```text
FAILED tests/unit/test_mapping_view.py::test_an_uncached_object_offers_load_fields
FAILED tests/unit/test_mapping_view.py::test_no_environment_bound_says_to_verify_it
FAILED tests/unit/test_mapping_view.py::test_load_fields_fetches_the_object_and_its_list_then_reads_the_cache
FAILED tests/unit/test_mapping_view.py::test_load_fields_with_no_object_lists_the_objects
FAILED tests/unit/test_mapping_view.py::test_load_fields_fetches_only_what_is_missing
FAILED tests/unit/test_mapping_view.py::test_load_fields_needs_an_environment_and_a_binding
FAILED tests/unit/test_mapping_view.py::test_a_failed_load_leaves_the_page_as_it_was
FAILED tests/gui/test_map_load_fields.py::test_load_fields_sits_on_the_title_row
FAILED tests/gui/test_map_load_fields.py::test_load_fields_fills_the_object_list_and_the_fields
FAILED tests/gui/test_map_load_fields.py::test_the_fetch_runs_off_the_window_thread
FAILED tests/gui/test_map_load_fields.py::test_a_failed_load_is_reported_and_can_be_tried_again
FAILED tests/gui/test_map_load_fields.py::test_without_an_environment_the_button_is_hidden
12 failed, 14 passed in 5.25s
```
