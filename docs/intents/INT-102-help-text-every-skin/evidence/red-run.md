# INT-102 red run

The test ran before the change (Dec 17), with the desktop in dark mode: 4 of 8 failed. In Standard and Glass the guide's page and About's notices were black (#000000) under the skin's dark text, as Venkat saw on macOS. After the stylesheet change, a link check added to the test failed in Dark and High contrast (the desktop's #0000ff on a dark page), which led to the app palette change.

```text
E       AssertionError: (<SkinId.STANDARD: 'standard'>, '#000000', '#0000ff')
E       AssertionError: (<SkinId.GLASS: 'glass'>, '#000000', '#0000ff')
E       AssertionError: (<SkinId.STANDARD: 'standard'>, '#000000')
E       AssertionError: (<SkinId.GLASS: 'glass'>, '#000000')
FAILED tests/gui/test_help_contrast.py::test_the_user_guide_reads_in_every_skin[standard]
FAILED tests/gui/test_help_contrast.py::test_the_user_guide_reads_in_every_skin[glass]
FAILED tests/gui/test_help_contrast.py::test_the_notices_in_about_read_in_every_skin[standard]
FAILED tests/gui/test_help_contrast.py::test_the_notices_in_about_read_in_every_skin[glass]
4 failed, 4 passed in 1.07s
E       AssertionError: (<SkinId.DARK: 'dark'>, '#181c23', '#0000ff')
E       AssertionError: (<SkinId.HIGH_CONTRAST: 'high_contrast'>, '#000000', '#0000ff')
```
