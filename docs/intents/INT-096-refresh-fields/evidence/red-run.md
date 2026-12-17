# INT-096 red run

The tests ran before the change (Dec 17): 7 failed. With fields saved, the button was off and read Load fields; there was no refresh and no age.

```text
FAILED tests/unit/test_mapping_view.py::test_load_fields_fetches_the_object_and_its_list_then_reads_the_cache
FAILED tests/unit/test_mapping_view.py::test_saved_fields_can_be_fetched_again
FAILED tests/unit/test_mapping_view.py::test_a_refresh_keeps_the_links - Asse...
FAILED tests/unit/test_mapping_view.py::test_age_words_read_plainly - ImportE...
FAILED tests/gui/test_refresh_fields.py::test_saved_fields_offer_refresh_with_their_age
FAILED tests/gui/test_refresh_fields.py::test_refresh_fetches_again_and_keeps_the_links
FAILED tests/gui/test_map_load_fields.py::test_load_fields_fills_the_object_list_and_the_fields
7 failed, 27 passed in 2.51s
```
