# INT-057: Home, header and status bar redesign

- **Release:** 0.3.0 (visual standard, second slice)
- **SPEC IDs:** §3.2 (Home: "quick offline import"), GUI-01, GUI-02, GUI-05, STO-08
- **ADRs touched:** none
- **Size:** about half a day; one Qt-free view module, one small painted widget, Home rebuilt
- **Status:** done
- **Mockup:** reviews/2026-12-15-visual-redesign/01-Home (the Dec 15 concept, the visual standard over mockup 01)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Home is the next screen in the order the BACKLOG gives, and the header bar and status bar go with it (BACKLOG: "With the Home redesign").

## Scope

- `ui/home_view.py` (no Qt): the six workflow steps (Import, Profile, Prepare, Map, Validate, Export or load), each step's state for a workspace from its stored artifacts and saved mappings (done, skipped, current, to do), the page that resumes the current step, the state word for the recent list (Empty, In progress, Validated, Completed), friendly times ("Today, 10:24 AM", "Yesterday, 3:17 PM", "Jan 20, 2:09 PM") and the table size line.
- `ui/presenter.py`: optional ports for saved mappings and table columns and for imports; each row carries its progress; `continue_card()` for the open workspace or else the newest recent one; details gain the progress and the newest table; `quick_import(path)` makes a workspace named after the file in the active client (Unassigned when none), imports the CSV (delimiter guessed, as `dlpp import` does), XLSX (first sheet) or Parquet file into it and opens it; a refused file leaves no workspace behind (archived).
- `ui/home_widgets.py`: `StepTracker`, the six steps painted as the concept draws them (a tick for done, a ring for the current step, an empty circle to do, a dash for skipped), with every state also in its tooltip and accessible description (GUI-05).
- `ui/shell.py` Home in the concept's layout: title and client line with Open workspace and New workspace (primary); the Continue working card (name, table line, tracker, Resume button); Recent workspaces (Workspace, Last opened, Datasets, State); Quick offline import as a card with Choose file; Unassigned kept below; Add client first when there is no client. Inter on Home.
- Header: the product mark, then the Environments toggle, workspace button, breadcrumb, Activity and Help, lighter as the concept draws it.
- Status bar: the open workspace and its client added; Salesforce state, disk check (a warning chip when not detected) and skin picker kept; workers line kept.
- `scripts/ui_screenshots.py --home`: Home over three synthetic workspaces at 1280x800, 1440x900 and 1920x1080 in all four skins.

## Out of scope

- Show folder in the details pane (opens the file manager): BACKLOG.
- Quick offline import on a background thread with progress: it runs on the window's thread with a wait cursor for now (BACKLOG).
- The other screens in the new look: one intent each after this one.

## Constraints

- No new Python library and no new icon file (the Lucide set already bundled covers it).
- Services and the presenter's existing rules stay; the Environment Manager dock and Context dock stay on Home.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_ui_polish.py`, `tests/gui/test_data_explorer.py`, `tests/unit/test_ui_presenter.py`. Assertions that may change, and why, in `tests/gui/test_shell.py`: Quick offline import works now (the 0.2.0 tooltip test becomes an import test), and the recent list's last column shows the workspace's progress while "Open now" in Last opened marks the open workspace.

## Decisions made before starting

- The concept is the visual standard; the rail stays icons only; Inter bundled (Venkat, Dec 15, 2026).
- Progress is read from what the workspace already stores; nothing new is recorded. A later step's evidence marks earlier unreached steps skipped, not done.
- The workspace keeps no source file name (INT-014), so the table line names the table's kind.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/home_widgets.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/app.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_home_view.py
- tests/unit/test_ui_home_presenter.py
- tests/gui/test_home.py
- tests/gui/test_shell.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_home_view.py | step states from artifacts and mappings, skipped steps, resume page and label, state words, friendly times, size line | module missing |
| tests/unit/test_ui_home_presenter.py | rows carry progress, continue card picks the open or newest workspace, details show progress, quick import of CSV, XLSX and Parquet, a refused file leaves no workspace | `progress` and `quick_import` missing |
| tests/gui/test_home.py | concept layout parts, one primary action per card, tracker states in words, Resume opens the step's page, quick import through the button, header product mark, status bar workspace, repaint per skin, Inter on Home | widgets missing |

## Done when

- [x] Home, the header and the status bar match the concept's layout over synthetic workspaces
- [x] Quick offline import works from Home for CSV, XLSX and Parquet
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
