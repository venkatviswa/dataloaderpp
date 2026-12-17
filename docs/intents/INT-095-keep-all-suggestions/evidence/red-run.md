# INT-095 red run

The tests ran before the change (Dec 17): 8 failed. The new tests found no Keep buttons and no way to keep suggestions at once; three existing tests failed on the new words.

```text
FAILED tests/gui/test_keep_all_suggestions.py::test_the_keep_buttons_hide_until_suggestions_wait
FAILED tests/gui/test_keep_all_suggestions.py::test_keep_all_shows_the_count_and_turns_save_on
FAILED tests/gui/test_keep_all_suggestions.py::test_keep_high_only_shows_when_some_are_below_high
FAILED tests/unit/test_mapping_view.py::test_save_waits_until_every_suggestion_is_reviewed
FAILED tests/unit/test_mapping_view.py::test_keep_all_suggestions_marks_every_one_reviewed
FAILED tests/unit/test_mapping_view.py::test_keep_high_only_leaves_the_rest_to_review
FAILED tests/unit/test_step_flow.py::test_map_says_how_many_columns_still_need_review
FAILED tests/gui/test_mapping_page.py::test_auto_suggest_then_save_keeps_a_numbered_version
8 failed, 51 passed in 2.83s
```
