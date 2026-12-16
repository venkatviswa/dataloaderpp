# INT-085 red run

Tests written first, run against placeholder modules before the picker existed (Dec 16, 2026). The one that passed checks that a CSV that isn't UTF-8 is refused and leaves no workspace, which the archive step already made true; the change moves the refusal before the workspace is made.

While building, the wrong-pick test's file changed: a UTF-16 file read as cp1252 doesn't fail (cp1252 reads almost any byte), so the test now uses an eleven-byte cp1252 file that UTF-16 refuses, picked as UTF-16 first and cp1252 second. It failed in this run either way.

```
FAILED tests/gui/test_encoding_picker.py::test_the_choices_are_the_encodings_the_cli_reads
FAILED tests/gui/test_encoding_picker.py::test_the_preview_shows_the_first_lines_as_each_encoding_reads_them
FAILED tests/gui/test_encoding_picker.py::test_the_preview_reads_a_few_lines_only
FAILED tests/gui/test_encoding_picker.py::test_the_picked_encoding_imports_the_file
FAILED tests/gui/test_encoding_picker.py::test_a_wrong_pick_is_refused_and_leaves_no_workspace
FAILED tests/gui/test_encoding_picker.py::test_the_dialog_opens_on_windows_and_shows_the_file
FAILED tests/gui/test_encoding_picker.py::test_changing_the_encoding_redraws_the_preview
FAILED tests/gui/test_encoding_picker.py::test_the_dialog_says_import_and_cancel
FAILED tests/gui/test_encoding_picker.py::test_a_file_that_isnt_utf8_asks_for_its_encoding_and_imports
FAILED tests/gui/test_encoding_picker.py::test_a_utf8_file_never_asks - Attri...
FAILED tests/gui/test_encoding_picker.py::test_cancelling_the_picker_imports_nothing
FAILED tests/gui/test_encoding_picker.py::test_a_wrong_pick_asks_again_with_the_reason
12 failed, 1 passed in 1.22s
```
