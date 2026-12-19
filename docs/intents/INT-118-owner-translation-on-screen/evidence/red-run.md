# INT-118 red run

Dec 19, 2026. The engine and service tests (`tests/unit/test_user_match.py`, `tests/unit/test_owner_translation.py`) were written alongside the new user match table, because the design changed while reading what INT-030 left (see the intent's decisions). The Map tests were written first and failed before the page work.

Presenter, before `mapping_view.py` had Match owner by:

```
tests/unit/test_owner_translation_view.py:17: in <module>
    from dataloaderpp.ui.mapping_view import (
E   ImportError: cannot import name 'OWNER_MATCH_WORDS' from 'dataloaderpp.ui.mapping_view'
ERROR tests/unit/test_owner_translation_view.py
1 error in 0.91s
```

Page, before `mapping_page.py` had the owner panel:

```
E       AssertionError: mapOwnerPanel
FAILED tests/gui/test_map_owner_translation.py::test_the_owner_row_offers_match_owner_by
FAILED tests/gui/test_map_owner_translation.py::test_matching_by_email_shows_the_translation_panel
FAILED tests/gui/test_map_owner_translation.py::test_check_owners_shows_the_counts_and_the_values
FAILED tests/gui/test_map_owner_translation.py::test_a_default_queue_is_kept_and_a_bad_name_is_refused
FAILED tests/gui/test_map_owner_translation.py::test_record_id_hides_the_panel_again
5 failed in 1.30s
```
