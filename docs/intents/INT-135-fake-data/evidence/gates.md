# INT-135 gates

Run on Dec 25, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-135 commit.

| Gate | Result |
|---|---|
| Lockfile | ok (faker 40.83.0 added; tzdata was already locked for Windows) |
| ruff lint and format | ok |
| mypy strict (257 files) | ok, no issues |
| Import contracts (9) | ok, all kept, with the new one: only `engines.fake_rows` imports `faker` |
| Tests with coverage | 6,386 passed, 2 skipped, 5 deselected in 612 s |
| Core branch coverage | at least 90% needed; ok |
| Model allowlist | ok, 0 models |
| Deny-list scan | ok |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI, and this intent adds a dependency (Faker), so the CI audit must pass before the intent closes. |

The first full run (same day) had 1 failure: `test_every_error_in_the_package_has_an_exit_code` found the two new errors without an exit code. `fake_data_request_invalid` now exits 2 and `fake_data_nothing_to_fill` exits 3, with a CLI test for each.

Still owed: a CI run on Windows and macOS (including the preview build, which bundles Faker's locale data into `dlpp` through PyInstaller's faker hook), after a push Venkat approves.

## The screen (boards 39 and 40)

Built Dec 25 on Venkat's "Build it as drawn". Full gate, same command:

| Gate | Result |
|---|---|
| ruff lint and format, mypy strict (259 files), import contracts (9) | ok |
| Tests with coverage | 6,413 passed, 2 skipped, 5 deselected in 690 s |
| Core coverage, model allowlist, deny-list, secret scan | ok, 0 secret findings |
| Dependency audit | could not run here (api.osv.dev HTTP 403); CI runs it |

The first run that day had 4 failures, all fixed before this run: the drop area's new link had no screen-reader name; the bundled guide copy was behind FEATURES.md; and the two data grid screenshots changed because Make up rows showed beside Add another table. Board 39 draws it beside Import file on an empty workspace, so it now shows only until the workspace has a table, and the baselines stay as they were.

New tests: `tests/unit/test_fake_rows_view.py` (15: the count is the plan's own field list, groups, required lookup warning, no environment, no saved schema, object not saved, nothing to fill, Refresh schema, make, another client refused before anything is made) and `tests/gui/test_import_make_up_rows.py` (12: button and link, preview count, fields choice redraws, "anyway", make then Continue to Profile, make again, Connect, Refresh schema, no workspace, screen-reader names, button hides once a table is in).

