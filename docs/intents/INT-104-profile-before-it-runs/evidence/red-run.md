# INT-104 red run

The tests ran before the change (Dec 17): 6 of 6 failed. There was no "No profile yet" card, no placeholder bars and no Profile now beside the title; the findings and fix buttons (8 controls) showed before the profile; and the table chooser showed with one table.

```text
E       AssertionError: noProfileCard
E       AssertionError: assert ['issuesTitle...eButton', ...] == []
E         Left contains 8 more items, first extra item: 'issuesTitle'
E       AssertionError: titleProfileButton
E       assert True is False
E        +  where True = <built-in method isVisible of PySide6.QtWidgets.QComboBox object ...>
E       AssertionError: noProfileCard
E       AssertionError: profilePreview
FAILED tests/gui/test_profile_before_run.py::test_before_the_profile_the_panel_says_so
FAILED tests/gui/test_profile_before_run.py::test_the_findings_and_fixes_wait_for_the_profile
FAILED tests/gui/test_profile_before_run.py::test_profile_now_leads_beside_the_title_until_the_profile
FAILED tests/gui/test_profile_before_run.py::test_the_table_chooser_shows_with_two_tables
FAILED tests/gui/test_profile_before_run.py::test_the_placeholders_go_once_profiled[noProfileCard]
FAILED tests/gui/test_profile_before_run.py::test_the_placeholders_go_once_profiled[profilePreview]
6 failed in 1.18s
```
