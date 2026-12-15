# INT-065: Advisor redesign

- **Release:** 0.3.0 (visual standard, tenth slice)
- **SPEC IDs:** §11.8, ADV-01 to ADV-09, ADV-11, GUI-01, GUI-02, GUI-04
- **ADRs touched:** none
- **Size:** about half a day; the Advisor page is re-laid, the advisor service and its rules stay
- **Status:** done
- **Mockup:** mockup 09 (approved Dec 14) in the Dec 15 visual standard, with the outside review's Advisor notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones") and said yes to carrying on with Advisor and then Quick Load (Dec 15, 17:24Z, "Yes proceed"). The review he shared asks the Advisor to lead with a decision summary (execution order, the API per object, estimated API calls, blocking issues, warning categories), then expandable recommendation cards (01 load order, 02 an API recommendation table, 03 risks), and to keep the rules deterministic with rule IDs in expandable explanations.

## Scope

- `ui/advisor_view.py` (no Qt):
  - `DecisionView`: the execution order (from the API lines, in the order the advice gives them) and whether it is any order, parents first or two passes; each object's API with its jobs, batches and requests (the same router and estimate the advice used); the estimated requests and Bulk batches in total (one describe per object added, as the cost line counts them); how many lines block; the warning categories by the rule each warning cites.
  - `AdviceCard` for 01 Load order (order and parent-link lines), 02 API recommendation (API and cost lines) and 03 Risks (blocks and warnings), each with its chip and tone; what was not checked stays its own list and shows inside Risks.
  - `AdviceRow` gains the rule IDs it cites, for the explanations.
- `ui/advisor_page.py`:
  - **Title row:** the page mark, Load Advisor, the line "Rule-based advice · nothing is written to Salesforce", and Get advice as the page's one primary.
  - **Describe the load (left):** unchanged in what it does; restyled as a card.
  - **Advice (right, scrolls):** the heading with the mode chip and the summary; the decision summary card; the three cards, each opening and closing, each with Show rule IDs; "All lines with rule IDs" (the full table, closed by default); Create draft plan (still off with its reason), the exports and the notes.
  - Everything the page paints itself takes the window's skin.
- `ui/shell.py`: the Advisor page gets the window's skin, and the Context pane steps aside on it.
- `scripts/ui_screenshots.py --advisor`: the page over a synthetic three-object scenario at three sizes in all four skins, plus one with every card's rule IDs shown at 1280x800.

## Out of scope

- Create draft plan from this advice: plans are made from the window later (unchanged reason).
- Any new rule, line or source in the advisor itself, and any change to the Markdown and JSON exports.
- The Quick Load page (INT-044 part 2).

## Constraints

- No new Python library and no new icon file.
- The advisor service, its rules and the presenter's existing behaviour stay (GUI-01). Nothing new talks to Salesforce; advice that reads the target still runs on the worker thread (GUI-04).
- Synthetic data only.
- Tests that must not change: `tests/gui/test_advisor_page.py`, `tests/unit/test_ui_advisor_view.py`, `tests/unit/test_core_advisor.py`, `tests/unit/test_cli_advise.py`.

## Decisions made before starting

- The page keeps its object names, its buttons' words and its signals, so the existing tests and the window drive it as before. The full advice table stays, inside the closed "All lines with rule IDs" card.
- The decision summary is worked out in the view from the advice and the same router the advice used, so it cannot disagree with the lines; a test holds its total against the cost line.
- A line shows in one card only: order and parent links in 01, API and cost in 02, blocks and warnings in 03.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/advisor_view.py
- src/dataloaderpp/ui/advisor_page.py
- src/dataloaderpp/ui/shell.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_advisor_decision.py
- tests/gui/test_advisor_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_advisor_decision.py | the execution order and its note (any order, parents first, two passes); each object's API, jobs, batches and requests; the total matching the cost line; blocking count and warning categories; the three cards' rows, chips and tones; rule IDs on each row | `DecisionView`, `AdviceCard` and the rule IDs missing |
| tests/gui/test_advisor_redesign.py | the title row with Get advice as the one primary; the decision summary filled after advice; the three cards opening and closing; Show rule IDs revealing each line's rules; the API table; not checked inside Risks; the full table closed by default; the empty state before advice; the repaint in a new skin; the window passing its skin and the Context pane stepping aside | widgets and attributes missing |

## Done when

- [x] The Advisor page matches the layout over synthetic data
- [x] Screenshots in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
