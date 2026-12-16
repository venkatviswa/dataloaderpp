# INT-057 gate run

Code in one commit: ddf9389. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,909 passed, 2 skipped, 5 deselected (68 more than the INT-044 part 1 run). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-057 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file. No Salesforce call; the screenshots use three synthetic workspaces with made-up accounts and contacts at example.com.

Owed by Venkat: his look at Home, from `screenshots/` and a run on his Mac.

## Done when

- The concept's layout: `tests/gui/test_home.py` (title and client line, New workspace the one primary action, Continue working card with the tracker and Resume opening the step's page, recent columns with "Open now" and the progress word, details with progress and the newest table, the product mark, quiet header buttons that still take focus, the open workspace in the status bar, Inter on Home), `tests/unit/test_ui_home_view.py` (steps, skipped steps, resume pages and labels, friendly times, size line), `tests/gui/test_shell.py` (two assertions changed as the intent allows).
- Quick offline import: `tests/unit/test_ui_home_presenter.py` (CSV with the delimiter guessed, XLSX, Parquet, Unassigned, an empty or unreadable file leaves no workspace and names no path, other kinds refused before anything is made) and `tests/gui/test_home.py` (through the button, a cancelled choice, a refused file).
- Every skin's contrast: `tests/unit/test_ui_skins.py` (now with text, muted and link on the tinted card) and `tests/gui/test_home.py::test_home_colors_keep_their_contrast` (state words 4.5:1 on panels; tracker text 4.5:1 and its circles 3:1 on the card).
- Fit at 1,440 px with both panes open, no clipped button: `tests/gui/test_ui_polish.py` (unchanged).
- Screenshots: `screenshots/` (12 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] An OS error from reading the file (a locked or missing file) escaped the window's error handling and could name the file's path; it is now a DataLoader++ message with no path, and the new workspace is archived.
- [Accessibility] The muted text and the to-do circles fell under 4.5:1 and 3:1 on the tinted Continue card in Standard and Dark; the card's secondary text moves toward the text color only as far as it needs, and the tracker uses it.
- [Quality] The recent list stretched over the page and pushed Quick offline import below the fold; the list sizes to its rows (four to eight) and every card is as tall as what it holds.

Known gaps, in BACKLOG: Show folder in the details pane, Quick offline import on a background thread, the source file name on the card.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
