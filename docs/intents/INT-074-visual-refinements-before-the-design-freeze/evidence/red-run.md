# INT-074 red run

The new and changed tests ran against the old source (`ui/` unchanged).

```text
E           AssertionError: advReadOnly
E             comparison failed
E       AssertionError: qlExecution
E         comparison failed
E       AssertionError: assert 18.0 == 21.0
E       AssertionError: assert 24.0 == 28.0
E       AssertionError: assert {'body', 'gri...section', ...} >= {'metric', 'p... 'supporting'}
E       AttributeError: 'ApprovalView' object has no attribute 'execution'
FAILED tests/gui/test_visual_refinements.py::test_page_titles_and_key_numbers_are_bigger
FAILED tests/gui/test_visual_refinements.py::test_supporting_text_is_13_px_on_the_advisor
FAILED tests/gui/test_visual_refinements.py::test_the_approval_reads_in_two_balanced_columns
FAILED tests/gui/test_visual_refinements.py::test_load_settings_read_at_supporting_size
FAILED tests/unit/test_ui_design_tokens.py::test_the_type_scale_steps_down_from_the_page_title
FAILED tests/unit/test_ui_design_tokens.py::test_point_sizes_follow_the_window_font[10.5-21.0]
FAILED tests/unit/test_ui_design_tokens.py::test_point_sizes_follow_the_window_font[14.0-28.0]
FAILED tests/unit/test_ui_design_tokens.py::test_text_roles_are_the_stylesheet_names
FAILED tests/unit/test_ui_quick_load_view.py::test_the_approval_screen_shows_the_load_and_its_safeguards
9 failed, 22 passed in 3.45s
```
