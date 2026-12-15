# INT-060: SOQL workbench redesign

- **Release:** 0.3.0 (visual standard, fifth slice)
- **SPEC IDs:** §9.2, EXP-02, GUI-01, GUI-02, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the page is re-laid, the editor gains line numbers, highlighting and completion
- **Status:** done
- **Mockup:** mockup 05 (approved Dec 14) in the Dec 15 visual standard, with the outside review's SOQL notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). The SOQL workbench is next in the BACKLOG's order, after Home (INT-057), the Environment Manager (INT-058) and Prepare (INT-059). The review he shared asks for an object explorer on the left, the editor and results in the middle, an inspector on the right, highlighting, line numbers, object and field completion, a resizable editor, copy of selected cells and a persistent read-only indicator.

## Scope

- `ui/soql_syntax.py` (no Qt): the SOQL tokens to color (keywords, strings, numbers, date literals) and the words to offer for completion (keywords, the objects, and the fields read so far).
- `ui/query_view.py` (no Qt): the run's facts for the inspector (object, rows read, query calls, records read live or with deleted ones, time), the safety chips (Production or Not production, and Read-only), the environment line, the fields read so far, and the tab-separated text of the picked rows for copying.
- `ui/query_widgets.py` (new): `SoqlEditor`, a plain text editor with a line-number gutter, monospace text, highlighting in the skin's colors and a completion popup (Ctrl+Space, or after two letters of a known word).
- `ui/skins.py`: SOQL token colors with text kept at the skin's contrast on the editor, in the contrast pairs; the safety banner card (warning tint for production, quiet tint otherwise).
- `ui/query_page.py`, laid out as the review draws it:
  - A page title row: the mark and title, the environment line under it, the safety chips beside the title, and the session's query history on the right.
  - The safety banner under the title: Production · read-only in words, on a warning card; read-only on a quiet card.
  - Left pane: Objects with the filter and the tree.
  - Centre: the editor card (SOQL heading, Include deleted, Check scope, Cancel, Run as the one primary) and the results card (title, Copy, Open as dataset, Export, the grid and paging), with a splitter between them so either can grow.
  - Right pane, the inspector: the run's facts and the export section (format, the note, Export…); Export shows and hides the export section.
  - Ctrl+C and Copy put the selected rows (or the page shown, when none is selected) on the clipboard with their header, tab separated.
- `ui/shell.py`: the Context pane steps aside on Query and on Prepare, as it does on the Data Explorer.
- `scripts/ui_screenshots.py --query`: the page over a synthetic Account describe and a scripted reader, after a run, at 1280x800, 1440x900 and 1920x1080 in all four skins.

## Out of scope

- Query tabs, favorites and saved queries: saved SOQL comes with the SQL console in V1 (mockup 05's answers); history stays this session's (BACKLOG).
- Field metadata in the inspector for the selected result column (BACKLOG).
- API consumption for the org today: the app counts the run's own calls only.
- Describing an object for completion before its fields are opened in the explorer: completion offers what was already read, so it never makes a call of its own.

## Constraints

- No new Python library and no new icon file.
- Services and the presenter's rules stay (GUI-01); no new Salesforce call.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_query_page.py`, `tests/unit/test_ui_query_view.py`, `tests/gui/test_ui_polish.py`.

## Decisions made before starting

- Completion uses only names already read, so typing never reaches Salesforce.
- Copy takes whole selected rows, as the grid selects rows.
- Decided while building: an icon per object in the explorer was left out, because the tree has no icon set for objects and no new icon file is allowed; the object names stay as they are.
- Decided while building: `tests/gui/conftest.py` ignores two more offscreen-platform notices, which the completion popup prints under the offscreen plugin only.
- Decided while building: a non-production environment's chip says "Not production", since it may be a sandbox or a Developer Edition.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/soql_syntax.py
- src/dataloaderpp/ui/query_view.py
- src/dataloaderpp/ui/query_widgets.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/shell.py
- scripts/ui_screenshots.py
- tests/gui/conftest.py
- tests/unit/test_ui_soql_syntax.py
- tests/gui/test_query_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_soql_syntax.py | keywords, strings, numbers and date literals found with their positions, case ignored, nothing inside a string; completion words for a prefix from keywords, objects and fields; the run's facts; copy text; token colors keep contrast in every skin | module and functions missing |
| tests/gui/test_query_redesign.py | title row, safety banner card, plain panes, inspector with facts and the export section, the splitter between editor and results, line numbers, highlighting formats, completion popup, Copy and Ctrl+C, the Context pane steps aside on Query and Prepare, colors follow the skin | page parts missing |

## Done when

- [x] The SOQL workbench matches the layout over synthetic data
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
