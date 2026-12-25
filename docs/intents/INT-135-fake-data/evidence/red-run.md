# INT-135 test runs

Dec 25, 2026, Linux.

`tests/unit/test_fake_data.py` (38 tests) was first run against the field rules and row maker: 27 failed and 11 passed. All 27 came from the test's own synthetic describe, which gave a field the type `base64`; the schema model takes letters only, so the fixture now uses `anyType` for the unsupported field. After that, 38 passed.

`tests/unit/test_cli_fake.py` (10 tests) passed on its first run.

`tests/gui/test_help_menu.py::test_the_notices_cover_every_runtime_library` failed once Faker was added (red), and passed after NOTICE named it and the help copy was refreshed (green).

Checks done by hand before the tests:

- `python -X importtime -c "import dataloaderpp.cli.main"` shows no `faker` import: Faker loads only when `dlpp fake` runs (about 0.28 s).
- 50,000 Contact rows in about 1.9 s; the same seed gave the same table; 50,000 emails, all unique and all on example.com.
