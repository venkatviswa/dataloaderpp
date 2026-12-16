# INT-091 red run

The new tests ran before the change (Dec 16). The unit file could not be collected: the presenter had no list of tests in words. The GUI file was run once the presenter part was in, before the page part, and could not be collected either: there were no condition cards.

```text
ERROR tests/unit/test_filter_builder.py
E   ImportError: cannot import name 'CONDITION_TESTS' from 'dataloaderpp.ui.prepare_view'
ERROR tests/gui/test_filter_builder.py
E   ImportError: cannot import name 'ConditionCards' from 'dataloaderpp.ui.prepare_widgets'
```
