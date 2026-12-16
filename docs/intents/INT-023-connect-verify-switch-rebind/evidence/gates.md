# INT-023 gate run

Code in one commit: 6b3897a. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,590 passed, 2 skipped, 5 deselected (51 new). mypy strict (182 source files), ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-023 is listed in docs/delivery/ci-owed.md.

No new library. No live Salesforce call: sign-in uses fake `sf` and browser openers, and the registry is a real SQLite file in a temporary folder.

Live run owed: Connect with the browser and with an `sf` alias, Test connection and Disconnect against Venkat's Developer Edition org (part of the INT-046 end-to-end run). A real sandbox refresh can't be staged there; the rebind is tested with a fake org ID change.

## Done when

- Connect with the browser or an `sf` alias, off the window's thread, with the org typed back for a first binding: `tests/gui/test_connect_dialog.py::test_connecting_with_sf_cli_verifies_off_the_window_thread`, `::test_a_refused_org_keeps_the_dialog_open_and_saves_nothing`, `tests/unit/test_ui_connect_view.py`.
- No password or token field, and no token, consumer key, username or instance URL in the window or the log (CON-13): `test_connect_dialog.py::test_the_connect_dialog_has_the_mockup_regions`, `::test_a_browser_sign_in_shows_no_token_anywhere`.
- A blocked connected app said plainly, with the note for the admin (CON-10): `::test_a_blocked_app_offers_what_to_send_the_admin`.
- Cancel keeps nothing: `::test_cancel_removes_a_sign_in_that_finishes_afterwards`.
- Test connection shows each check (ENV-06): `::test_test_connection_fills_the_last_verification`, `tests/unit/test_signin_rebind.py`.
- Disconnect only by an explicit action, and a browser sign-in revoked at Salesforce (ENV-10): `::test_disconnect_asks_then_revokes`, `test_signin_rebind.py`.
- Choosing in the tree never changes source or target (ENV-08, GUI-04): `::test_choosing_in_the_tree_never_changes_source_or_target`.
- A changed org ID blocks plans; rebind is explicit, adds binding version 2 and keeps the old one (ENV-12): `::test_a_refresh_shows_the_banner_and_rebind_clears_it`, `test_signin_rebind.py`, `tests/unit/test_plan_service.py`.
- Closing the window answers a waiting question with no: `::test_closing_the_window_answers_a_waiting_question_with_no`.
- Check scope and the Query page's first connect run on worker threads (INT-025 nit): `tests/gui/test_query_page.py`.
- Red run: `red-run.md`. Screenshots: `screenshots/` (the Connect dialog and the window after a refresh, in the four skins).

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Quality] The screenshots showed the last verification as a table cut off in the context pane and the window growing past 900 px. Each check is now one row, and the details pane scrolls; a test checks the window's minimum height.
- [Quality] Dark skins drew the chosen radio button fainter than the others; radio buttons now follow each skin.
- [Quality] The controller said it was idle as soon as the worker's thread ended, before the result reached the window. It now stays busy until the result is shown, so a second action can't start in between.

Nits:

- [Security] Revoking at Salesforce is best effort: offline, the keyring entry is still deleted and the token stays valid at Salesforce until it expires. The log event is `refresh_revoked` either way, as in INT-022; it records the attempt.
- [Quality] Cancel can't stop the browser's wait (see Departures).
- [Quality] The Query page's connection and the tree's state are separate this release.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
