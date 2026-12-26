# INT-144 gates

Run on Dec 26, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-144 part 2 commit.

| Gate | Result |
|---|---|
| Lockfile | ok, no change (no new library) |
| ruff lint and format | ok |
| mypy strict (286 files) | ok, no issues |
| Import contracts (9) | ok, all kept |
| Tests with coverage | 6,706 passed, 2 skipped, 5 deselected in 724 s |
| Core branch coverage | at least 90% needed; ok |
| Model allowlist, deny-list scan | ok |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI; this intent adds no library. |

The first full run that day had 1 failure: `test_the_sheet_lists_every_key_the_app_binds_and_no_other` found Ctrl+7 bound but not listed. The key sheet now names Ctrl+4 Mask through Ctrl+7 Load, lists the Mask page's Ctrl+Enter (Scan the table), and the test builds the Mask page so that key is checked too.

New tests: `tests/unit/test_ui_mask_view.py` (12: the newest table that can be masked, scan rows with redacted shapes only, SSN samples with every digit hidden (made-up values in the never-issued 900 area), only-blocking filter, side panel detail, save and undo a rule, starters and settings, key create and rotate, no table when masking can't finish, run lines, gate verified then approved, strict for the client and the workspace) and `tests/gui/test_mask_page.py` (6: scan on a worker, review and save a field, mask with fixtures then verify and approve, policy segment, gate blocked without a scan, strict switches).

The 12 screenshot baselines were regenerated for the 7-step strip and the shield on the rail, and checked by eye.

Screenshots from synthetic data (not committed): mask-fields, mask-policy and mask-gate in Standard and Dark at 1440 x 900.

Still owed: a CI run on Windows and macOS after a push Venkat approves.
