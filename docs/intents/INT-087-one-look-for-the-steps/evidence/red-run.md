# INT-087 red run

`tests/gui/test_step_look.py` ran against the code before the change (Dec 16). `home_view` had no `STEP_ICONS`, so the file could not even be collected, and every test in it failed with it.

```text
ERROR tests/gui/test_step_look.py
E   ImportError: cannot import name 'STEP_ICONS' from 'dataloaderpp.ui.home_view'
```

`tests/gui/test_step_strip.py` already covered the strip; its two name checks were changed from "Step N: Name" to "Step N of 6: Name" with the change.
