# INT-099 red run

The tests ran before the change (Dec 17). First the module failed to import (no `prefer_code_fields`). With a stub that returned the suggestions unchanged, 7 of 13 failed: the three check codes did not exist, codes in BillingState passed, an unlisted country passed, state codes with no country code passed, and Auto-suggest kept BillingState for a column of codes. The 6 that passed were the cases that should not change (picklists off, codes with their country, full names) and the state-against-country check, which the dependent picklist check already made.

```text
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/unit/test_address_picklists.py:18: in <module>
    from dataloaderpp.engines.mapping import prefer_code_fields, suggest_mapping
E   ImportError: cannot import name 'prefer_code_fields' from 'dataloaderpp.engines.mapping' (/home/user/dlpp-repo/src/dataloaderpp/engines/mapping.py)
=========================== short test summary info ============================
ERROR tests/unit/test_address_picklists.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.29s
FAILED tests/unit/test_address_picklists.py::test_the_new_checks_block_and_have_words
FAILED tests/unit/test_address_picklists.py::test_codes_sent_to_the_name_field_are_blocked
FAILED tests/unit/test_address_picklists.py::test_a_name_that_is_neither_listed_nor_a_code_is_blocked
FAILED tests/unit/test_address_picklists.py::test_a_state_code_needs_a_country_code
FAILED tests/unit/test_address_picklists.py::test_a_country_name_does_not_stand_in_for_the_code
FAILED tests/unit/test_address_picklists.py::test_a_blank_country_code_in_a_row_blocks_that_row
FAILED tests/unit/test_address_picklists.py::test_code_like_values_suggest_the_code_field
7 failed, 6 passed in 0.68s
```
