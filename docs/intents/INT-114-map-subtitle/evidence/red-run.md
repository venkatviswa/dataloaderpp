# INT-114 red run

`pytest tests/unit/test_map_subtitle.py` before the change (Dec 17):

```
FAILED tests/unit/test_map_subtitle.py::test_the_line_names_no_left_panel - A...
FAILED tests/unit/test_map_subtitle.py::test_the_line_says_what_the_connect_card_says
2 failed in 0.75s
```

Both failed on the old line, "Pick a target environment in the left panel to read its fields".
