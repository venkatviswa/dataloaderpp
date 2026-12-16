# INT-043 gate run

Code in one commit: ee557ec. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,775 passed, 2 skipped, 5 deselected (36 new). mypy strict (196 source files), ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-043 is listed in docs/delivery/ci-owed.md.

No new library, no new icon (lightbulb, plus, trash-2, table-2 and download were already bundled). No Salesforce call: describes and limits are fakes.

Hand look owed: Venkat's look at the Advisor page on his Mac, offline and against a bound sandbox (snapshot first, then with the snapshot off).

## Done when

- Mockup 09 in the window: `tests/gui/test_advisor_page.py::test_the_page_says_it_only_advises_and_draft_plans_wait`, `::test_the_window_shows_the_advisor_page`; screenshots in four skins.
- Citations and Not checked: `::test_offline_advice_from_typed_counts` (every line carries "Cites", Not checked listed apart), `tests/unit/test_ui_advisor_view.py::test_offline_advice_reads_nothing_and_says_so`.
- Snapshot and connected: `tests/gui/test_advisor_page.py::test_a_target_uses_the_snapshot_until_it_is_turned_off`, `::test_an_unbound_target_is_explained`, `tests/unit/test_ui_advisor_view.py::test_a_target_defaults_to_the_schema_snapshot`, `::test_turning_the_snapshot_off_signs_in_and_reads_limits`, the snapshot tests in `test_core_advisor.py` and `test_advisor_service.py`.
- Counts (ADV-01): `tests/gui/test_advisor_page.py::test_count_from_a_table_marks_it_measured`, `tests/unit/test_ui_advisor_view.py::test_counts_are_typed_or_measured_with_the_table_named`.
- Exports (ADV-11): `tests/gui/test_advisor_page.py::test_exports_go_where_the_person_picks`, `tests/unit/test_ui_advisor_view.py::test_exports_match_the_cli_and_leave_no_values`.
- Red run: `red-run.md`. Screenshots: `screenshots/`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] Snapshot advice failed outright when one object wasn't in the schema cache; it now names that object as not checked, and connected advice still fails on a missing describe (`test_snapshot_names_objects_missing_from_the_cache`, `test_connected_still_fails_on_a_missing_describe`).
- [Quality] The first screenshots cut the operation boxes to "Inser" and pushed the citation column off the right edge; the boxes have fixed widths and each citation sits under its line.
- [Quality] In Dark the record count boxes were white with pale text: spin boxes had no skin rule. They now take the text-box look in every skin.

Known gap: offline advice in the window has no place for declared relationships, so it gives no load order between objects. Recorded in BACKLOG.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
