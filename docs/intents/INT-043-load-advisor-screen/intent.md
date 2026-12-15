# INT-043: Load Advisor screen

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.8, ADV-01 to ADV-09 and ADV-11 (ADV-10 is V2), §3.2, GUI-04
- **ADRs touched:** none (ADR-014 chose a rule-based advisor)
- **Size:** one day; one presenter, one page, a small change to the advisor's mode
- **Status:** in progress
- **Mockup:** docs/diagrams/mockups/09-load-advisor.md (mockup 09, approved Dec 14)

## Why

People start with a question ("200 accounts and 500 contacts: what should I do?") before they have a mapping. INT-041 answers it in the terminal with `dlpp advise`; this puts the same answer in the window: describe the load, pick the target if there is one, and read the order, parent links, API, blocks, cost and what was not checked, each line with what produced it. Mockup 09.

## Scope

- `ui/advisor_view.py` (Qt-free): `AdvisorPresenter` over the advisor service, the workspace's tables and saved mappings, and an advisor sources port.
  - The scenario rows: object, records, operation and whether the count was typed or measured. Add and remove rows; type a count (typed); count a row from a workspace table (measured, ADV-01); "Use saved mappings" adds a row for each saved mapping's object and operation.
  - The target: the environment picked in the tree, shown with its path, or none.
  - Three modes, named in words on the screen: Offline (no target: declared nothing, every org check listed as not checked), Schema snapshot (the target's cached metadata, no request) and Connected (signs in with the saved sign-in for describes and `/limits`, read-only).
  - Get advice builds the `Scenario`, runs the advisor and holds the `Advice`; the advice grouped by section with a state symbol and words per line and the citation beside it; the not-checked lines on their own.
  - Exports: Markdown and JSON to a file the person picks (ADV-11); never replaces a file without the save dialog's own question.
- `ui/advisor_page.py`: the Advisor page laid out as mockup 09: "Describe the load" (rows table, the typed or measured line, + Add object, Use saved mappings, Count from table, Target, Offline: use the schema snapshot only, Get advice, the read-only note) and "Advice" (heading with the scenario, the lines by section, Not checked, Create draft plan, Export Markdown, Export JSON, the determinism note); the status bar line "Advisor rules v1 · no model used". Connected advice runs off the window's thread.
- `core/advisor.py`: `Mode.SNAPSHOT`; `advise(..., snapshot=True)` marks advice built from cached describes as Schema snapshot instead of Connected. `application/advisor/service.py`: `AdvisorService(..., snapshot=...)`.
- `ui/app.py`: `advisor_connector(environ)` gives the page the cached schema (snapshot) or the connected schema and `/limits` client (connected); the window gets an `AdvisorPresenter`. `bootstrap.ConnectedReads` gains its `/limits` client.
- `ui/shell.py`: the Advisor rail item opens the page; the page follows the environment picked in the tree.

## Out of scope

- "Create draft plan from this advice" (ADV-09): plans are not made from the window yet (`dlpp plan create` and the plan step, INT-045 part 2). The button shows, turned off, with that reason (BACKLOG).
- Declared relationships and external IDs typed in the window (offline load order and links): an offline scenario with no target is ordered by name with the relationships listed as not checked; scenario files with declared relationships stay with `dlpp advise` (BACKLOG).
- Preflight and lookup reports from a validation run fed into the advice (the window's Blocks come from describes and the router; Validate shows row checks).
- The LLM follow-up layer (ADV-10): V2.

## Constraints

- No new library. Read-only: the page and presenter hold no writer, no plan service and no job service; connected advice uses describe and `/limits` reads only (AC-35).
- No record values: the scenario holds object names, counts and operations; exports carry what `render_markdown` and the advice's JSON carry.
- Sign-in and every Salesforce read run off the window's thread.
- Tests that must not change: `tests/unit/test_core_advisor.py`, `tests/unit/test_advisor_service.py`, `tests/unit/test_cli_advise.py`, `tests/security/test_advisor_read_only.py`. Assertions that may change, and why: `tests/gui/test_shell.py` or `tests/gui/test_ui_polish.py` if they expect Advisor to be a 0.4.0 placeholder.

## Decisions made before starting

- The mockup's checkbox "Offline: use the schema snapshot only" is on by default when a target is picked: the schema snapshot needs no sign-in. Turning it off signs in.
- Advice from cached describes is labelled Schema snapshot, not Connected, because nothing was read from the org; `/limits` is then not checked.
- Each row's count source shows in words; the line under the rows names which counts were typed and which measured, and from which table.
- Exports are written through the save dialog; the default names are `load-advice.md` and `load-advice.json`.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/advisor_view.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/application/advisor/service.py
- tests/unit/test_ui_advisor_view.py
- tests/unit/test_core_advisor.py
- tests/unit/test_advisor_service.py
- tests/gui/test_advisor_page.py

## Departures

- `src/dataloaderpp/ui/skins.py`: spin boxes had no skin rule and showed white in Dark; the record counts are the app's first spin boxes, so they get the field look of a text box.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_advisor_view.py | rows, typed and measured counts, saved mappings, three modes, advice by section, exports, nothing written to the org | module missing |
| tests/unit/test_core_advisor.py | snapshot advice is labelled Schema snapshot and lists `/limits` as not checked | `snapshot` not accepted |
| tests/unit/test_advisor_service.py | the service passes snapshot through | `snapshot` not accepted |
| tests/gui/test_advisor_page.py | the page matches mockup 09; Get advice through the button; export through the dialog; the tree target follows; connected advice off the window's thread | module missing |

## Done when

- [x] The Advisor rail item opens the page, laid out as mockup 09, in all four skins
- [x] Every advice line on screen shows its citation; Not checked lines are never shown as passed
- [x] Exports in Markdown and JSON match `dlpp advise` for the same scenario
- [x] Screenshots in `evidence/screenshots/` in Standard, Dark, High contrast and Glass
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
