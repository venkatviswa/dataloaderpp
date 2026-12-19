# INT-121: Import a large file without freezing the window

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, §3.2
- **ADRs touched:** none
- **Size:** about one day part-time
- **Status:** done (Dec 19, 2026; local commit, CI owed)
- **Mockup:** none (a bar in the window's current look; screenshots in `evidence/screenshots/`)

## Why

Venkat, Dec 18: "Add 3 to 6 as intents", from a list of gaps left after INT-116 and INT-117. Quick offline import and Import read the file on the window's thread under a wait cursor (INT-057, `ui/presenter.py` `_import_file`), so a large file holds the whole window until it is read.

## Scope

- Import (Home's Quick offline import, the Import step, Replace this file, Add another table) reads the file on the worker (`ui/workers.py`), as Prepare runs do.
- The page shows progress (rows or bytes read where the reader can tell, otherwise a busy line naming the file) and a **Cancel** button; the rest of the window stays usable, and the steps that need the table wait for it.
- Cancel leaves the workspace as it was: no half table, and the old table stays current on Replace.
- Errors (encoding, unreadable file) come back to the page as they do today.

## Out of scope

- Streaming the parse itself (backlog: Stream large CSV imports).
- Importing several files at once (backlog: multi-file import).

## Constraints

- No new library. Tests that must not change: `tests/security/`. Unit tests stay free of Qt (headless CLI job).

## Open questions

- None yet.

## Decisions made while building

- The bar sits over the pages, under the header, on every page, not on the Import page only: a quick import starts from Home, and the person may go to another page while the file reads. It names the file and its size, with a busy bar and Cancel.
- The parse is not streamed (backlog: Stream large CSV imports), so it can't say how far it got. The bar shows the file's name and size, not rows read.
- Cancel is checked between the import's steps: after the copy, after the parse and just before the commit (`ImportCancelledError` in `core/imports.py`). A cancel during a long parse takes effect when the parse ends, and nothing is stored: no artifact, no import record, no scratch file. A cancel that arrives after the commit is too late; the table is kept and the status bar says it was imported.
- A cancelled quick import archives the workspace it made, as a refused file already did. On Replace this file the old table stays the one Prepare and Map use.
- The worker only reads. Opening the new workspace and moving the pages happen on the window's thread (`read_quick_import`, then `finish_quick_import`).
- The workspace an import goes into is fixed when it starts (`import_target`). If another workspace is opened while the file reads, the table lands in the first one and the open one stays as it is.
- One import at a time: a second pick or drop says an import is already running.
- The steps keep working on the tables already in the workspace; the new table shows when the read ends. A quick import has no workspace until then.
- Closing the window cancels an import still reading.
- `ui/workers.py` and `ui/data_page.py` needed no change: the import calls are in `ui/shell.py`, and the existing `Worker` covers them. Prepare runs are not on a worker today, so the bar follows the Query and Quick Load pattern (a line naming the work and a Cancel that stops at the next step).
- The CLI never cancels an import; `import_cancelled` maps to the refused exit code so every typed error has one.

## Files that change

- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/application/imports/service.py
- src/dataloaderpp/core/imports.py
- src/dataloaderpp/cli/exit_codes.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_background_import.py | Import runs on the worker and the window answers while it reads | blocks the window |
| tests/gui/test_background_import.py | Cancel leaves no new table and keeps the old one current on Replace | no Cancel |
| tests/unit/test_import_cancel.py | A cancelled import writes nothing to the workspace | (guard) |
| tests/gui/test_background_import.py | A read error comes back to the page as before | (guard) |
| tests/gui/test_background_import.py | A second import waits for the first | (added while building) |
| tests/unit/test_import_cancel.py | A cancelled quick import leaves no workspace; the read opens nothing until the window finishes it | (added while building) |
| tests/gui (import tests) | The tests that import through the window wait for the read with `wait_for_import` | (changed while building) |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md` (dependency audit owed to CI)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
