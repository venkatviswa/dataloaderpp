# INT-056 gate run

Code in one commit: 555eba0. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,805 passed, 2 skipped, 5 deselected (30 more than INT-043). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-056 is listed in docs/delivery/ci-owed.md.

No new Python library. Inter 4.1 font files (OFL 1.1, Venkat's yes on Dec 15) and 11 Lucide icons (ISC, approved Dec 14) are bundled with their licenses and checksums. No Salesforce call; the screenshots use 5,000 synthetic rows with example.com addresses and 555-01xx phone numbers.

Owed by Venkat: his acceptance of the look before INT-057 starts, from `screenshots/` and a run on his Mac.

## Done when

- Tokens and typography: `tests/unit/test_ui_design_tokens.py`, `tests/gui/test_data_explorer.py::test_inter_is_bundled_at_the_body_size`, `::test_the_data_explorer_alone_uses_inter_at_the_application_size`.
- The Data Explorer to the concept: the rest of `tests/gui/test_data_explorer.py` (one primary action, header meta per column, numbers right and missing marked, selected column underlined and tinted, formats as bars, inspector width, More and Sort menus, repaint per skin, docks hidden and restored), `tests/unit/test_ui_data_view.py` (column meta, figures, format bars, findings), `tests/gui/test_data_page.py`.
- Every skin's contrast: `tests/unit/test_ui_skins.py`.
- Fit at 1,440 px with both panes open, no clipped button: `tests/gui/test_ui_polish.py::test_the_work_pages_fit_1440_with_both_panes_open` (unchanged), 1,430 px at most.
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] Inter made the window font widened the Map and Validate pages so the window needed 1,502 px with both panes open; the fit test only caught it when another test had installed the font first. Inter is now on the Data Explorer alone, at the application size, and no test leaves the application font changed.
- [Correctness] The Data page's own minimum (the size line, the table picker and "Columns (12 of 12)") pushed every page past 1,440 px, since the page stack takes its largest page's minimum. Supporting labels now give up width first, and the Columns button keeps one label with the count in its tooltip and hidden columns named after the row count.
- [Quality] Header sections cut their names short; sections now size to the name, the icon and the padding.
- [Quality] The first screenshots scrolled away from the first columns and clipped the findings list; the window scrolls to the left after selecting, and the lists size to their rows.

Known gaps, in BACKLOG: the other screens (INT-057 onward), the header and status bar restyle, the source file name in the title, page numbers in the pager, the density switch.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
