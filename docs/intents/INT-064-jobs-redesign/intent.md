# INT-064: Jobs redesign

- **Release:** 0.3.0 (visual standard, ninth slice)
- **SPEC IDs:** §11.3, ENV-06, ENV-08, GUI-01, GUI-02, GUI-04, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the Jobs page is re-laid, the job, plan and reconcile services stay
- **Status:** done
- **Mockup:** mockup 08 (approved Dec 14) in the Dec 15 visual standard, with the outside review's Jobs and Errors notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Jobs follows Validation (INT-063) in the BACKLOG's order. The review he shared scores the Jobs mockup 7/10 and asks for an operations console: a searchable job history with status icons on the left; the selected job's details, progress and reconciliation in the middle; error details beside them; tabs for Overview, Errors, Records, Timeline and Artifacts; a job timeline; and, for an ended job, the outcome and the next action first ("completed with errors, 3 committed · 2 failed, all rows accounted for, Review errors · Create retry table"). It asks to keep the safeguards on revealing values, unknown outcomes and retry approval.

## Scope

- `ui/jobs_view.py` (no Qt):
  - each job row carries its state word without the symbol, its icon (a Lucide shape already in the app), its chip tone, its API in a word and the text a search matches;
  - `matches(row, text)`: every word of the search is in the row's title, environment, state, API or start time;
  - the detail carries the outcome headline ("Insert to Acme UAT completed with errors"), the counts line, the rows with errors for the Review errors action, the quality bar's segments (committed, failed, not sent, unknown), the stages (Approved, Sending, Running, Collecting results, the outcome) with the time each was reached, the journal as timeline lines (time, state, what happened, counts), the stored result files (kind, rows, stored as) and the reconciled rows (row, outcome, Salesforce ID, error codes; never field values).
- `ui/jobs_page.py`:
  - **Title row:** the page mark, Jobs and the workspace's line.
  - **Job history (left):** a search box and the filter, the jobs painted as rows (an icon in the state's tone, the title over the environment, API and start time, the state as a chip), and the closing note.
  - **Selected job:** the title, the state as a chip, the API, Cancel job when it applies; the outcome card with the headline, the counts line, the line that adds them up and the next actions (Review errors, Create retry table…).
  - **Tabs:** Overview (target, org ID, plan hash, approval, the five tiles, the quality bar, the stages and the 7-day note), Errors (the error groups on the left; the meaning, the rows with values hidden, Reveal and the values note on the right), Records (every reconciled row with its outcome, ID and code, filtered by outcome), Timeline (the journal, painted as a rail), Artifacts (the stored result files).
  - Everything the page paints itself takes the window's skin.
- `ui/shell.py`: the Jobs page gets the window's skin, and the Context pane steps aside on it.
- `scripts/ui_screenshots.py --jobs`: the page over synthetic jobs with a partly failed job picked, at three sizes in all four skins, plus the Errors and Timeline tabs at 1280x800.

## Out of scope

- Starting a job, the approval dialog and the typed confirm: the Quick Load page (INT-044 part 2).
- Export results, Open run folder and an API-calls count: no service gives them yet (BACKLOG, "Open run folder and API calls").
- Errors and records for a Bulk job: they need the upload rebuilt from the connected schema (unchanged; the page says so).
- A change to what the journal stores.

## Constraints

- No new Python library and no new icon file.
- The services, the journal and the presenter's rules stay (GUI-01). Nothing new talks to Salesforce. Values stay hidden until Reveal is confirmed; Retry makes a table, never a plan or a job; Unknown rows are never sent again.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_jobs_page.py`, `tests/unit/test_ui_jobs_view.py`.

## Decisions made before starting

- The page keeps its object names, its buttons' words and its signals, so the existing tests and the window drive it as before. The job list stays a table with one painted column.
- Create retry table… moves from the Errors card to the outcome card's actions and stays the one primary; Review errors opens the Errors tab.
- Records shows the Salesforce record ID beside the row number: an ID is not a field value, and the service already holds it. Values still need Reveal.
- Unknown rows draw in the neutral tone and not sent in the warning tone, so the bar never shows an unknown row as committed.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/jobs_view.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/shell.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_jobs_console.py
- tests/gui/test_jobs_redesign.py
- tests/unit/test_gui_test_rules.py is unchanged; the new `RecordsModel` passes the model tester in tests/gui/test_jobs_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_jobs_console.py | row icon, chip, state word, API word and search; the outcome headline and counts line per state; the bar's segments; the stages and their times; the timeline lines; the result files; the reconciled rows without values | attributes and functions missing |
| tests/gui/test_jobs_redesign.py | the title row; the search box narrowing the history; painted history rows; the outcome card with Review errors opening the Errors tab and Retry as the one primary; the five tabs with counts; the Records filter; the timeline rail; the artifacts; the repaint in a new skin; the window passing its skin and the Context pane stepping aside | widgets and attributes missing |

## Done when

- [x] The Jobs page matches the layout over synthetic data
- [x] Screenshots in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
