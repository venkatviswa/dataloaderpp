# INT-058 gate run

Code in one commit: 33b582f. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,943 passed, 2 skipped, 5 deselected (34 more than the INT-057 run). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-058 is listed in docs/delivery/ci-owed.md.

No new Python library or font. Seven Lucide icons copied from the approved 1.91.0 tarball (sha512 checked). No Salesforce call; the screenshots sign in through the test suite's fake Salesforce CLI over a synthetic estate.

Owed by Venkat: his look at the Environment Manager, from `screenshots/` and a run on his Mac.

## Done when

- The concept's layout: `tests/gui/test_environments_page.py` (no left dock, the page's title and Add environment, the header button opens the page and goes back, View org details opens it, the Context pane hides there, chips, tabs, Write access row, profile card, Set as source and Set as target beside the main action, "…" menu, the note, a client with no chips or note, Add environment into the selected family or the Add menu, tree icons), `tests/unit/test_ui_environments_view.py` (row order, chips for sandbox, production, writable production and archived, the note, the actions beside the main one), `tests/unit/test_ui_connect_view.py` (the profile card after a sign-in and a disconnect), `tests/gui/test_connect_dialog.py` (Connected in the header for a verified environment only).
- Every skin's contrast: `tests/gui/test_environments_page.py` (each chip tone at 4.5:1 in all four skins) and `tests/unit/test_ui_skins.py`.
- Older tests changed only as the intent allows: `test_shell.py`, `test_environment_dock.py`, `test_data_explorer.py`, `test_polish_two.py`, `test_connect_dialog.py`, `test_ui_environments.py`. `test_ui_polish.py`, `test_home.py` and `test_ui_presenter.py` unchanged.
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] The header always said Not connected, even for an environment verified this session; it now says Connected for a verified environment, and the status bar's Salesforce line is right from the start.
- [Quality] The breadcrumb wrapped under its chips, the tabs drew as pills and the profile card repeated its sign-in method ("Salesforce CLI Salesforce CLI"); the breadcrumb stays on one line, the tabs are underlined and the method shows only when it differs from the name.
- [Quality] An eighth icon (`lock`) was copied but never drawn; it was removed.

Known gaps, in BACKLOG: Domain and Last verified rows, a full History, Read-only as a chip in the tree row (the row's words are cut short for production in the 340 px column).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
