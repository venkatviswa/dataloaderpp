# INT-111 red run

`pytest tests/unit/test_two_pass_only_when_mapped.py` before the fix (Dec 17):

```
FAILED tests/unit/test_two_pass_only_when_mapped.py::test_an_unmapped_self_lookup_gives_no_two_pass_warning
FAILED tests/unit/test_two_pass_only_when_mapped.py::test_a_mapped_self_lookup_still_warns
FAILED tests/unit/test_two_pass_only_when_mapped.py::test_the_loaded_fields_ignore_case
FAILED tests/unit/test_two_pass_only_when_mapped.py::test_the_service_passes_the_loaded_fields_on
FAILED tests/unit/test_two_pass_only_when_mapped.py::test_quick_loads_check_passes_the_mapped_fields
5 failed, 1 passed in 1.09s
```

Each failure was `TypeError: advise() got an unexpected keyword argument 'loaded'`; the one
pass is the unchanged behaviour with no loaded fields.
