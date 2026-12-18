# INT-121: Import a large file without freezing the window

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, §3.2
- **ADRs touched:** none
- **Size:** about one day part-time
- **Status:** planned (after INT-120)
- **Mockup:** none expected (progress and Cancel in the Import page's current look, as Prepare runs)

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

## Files that change

- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/workers.py
- src/dataloaderpp/ui/data_page.py
- src/dataloaderpp/ui/home_view.py
- src/dataloaderpp/application/imports/service.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_background_import.py | Import runs on the worker and the window answers while it reads | blocks the window |
| tests/gui/test_background_import.py | Cancel leaves no new table and keeps the old one current on Replace | no Cancel |
| tests/unit/test_import_cancel.py | A cancelled import writes nothing to the workspace | (guard) |
| tests/gui/test_background_import.py | A read error comes back to the page as before | (guard) |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
