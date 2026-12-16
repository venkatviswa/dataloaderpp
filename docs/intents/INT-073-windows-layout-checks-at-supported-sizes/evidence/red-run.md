# INT-073 red run

The new layout checks ran with the harness and tests in place and the old `ui/skins.py`, before menu buttons were capped at the control height. The squeezed "+ Add step" button in Prepare is named at all three sizes in every skin (one item per size; the first is shown).

```text
E       AssertionError: assert ['prepare at ...needs 107x39'] == []
E         
E         Left contains 3 more items, first extra item: 'prepare at 1280x800: addStepButton: 107x36, needs 107x39'
E         Use -v to get more diff
E       AssertionError: assert ['prepare at ...needs 107x39'] == []
E         
E         Left contains 3 more items, first extra item: 'prepare at 1280x800: addStepButton: 107x36, needs 107x39'
E         Use -v to get more diff
E       AssertionError: assert ['prepare at ...needs 109x41'] == []
E         
E         Left contains 3 more items, first extra item: 'prepare at 1280x800: addStepButton: 109x38, needs 109x41'
E         Use -v to get more diff
E       AssertionError: assert ['prepare at ...needs 107x39'] == []
E         
E         Left contains 3 more items, first extra item: 'prepare at 1280x800: addStepButton: 107x36, needs 107x39'
E         Use -v to get more diff
FAILED tests/gui/test_layout_sizes.py::test_the_work_pages_fit_every_supported_size[standard]
FAILED tests/gui/test_layout_sizes.py::test_the_work_pages_fit_every_supported_size[dark]
FAILED tests/gui/test_layout_sizes.py::test_the_work_pages_fit_every_supported_size[high_contrast]
FAILED tests/gui/test_layout_sizes.py::test_the_work_pages_fit_every_supported_size[glass]
4 failed, 10 passed in 5.96s
```
