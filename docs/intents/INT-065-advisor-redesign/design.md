# INT-065 design

The layout follows mockup 09 and the outside review's Advisor notes; the advisor service, its rules and the exports stay.

## Chosen approach

- `advisor_view.py` (no Qt) works out everything new the page shows from the advice it already had:
  - `DecisionView`: the execution order from the API lines, in the advice's order, with a note (any order, one object, parents first, two passes); each object's API, jobs, batches and requests from the same `recommend` and `estimate_cost` the advice used; the requests in total with one describe per object added, as the cost line counts them; the blocking count; the warning categories, named by the rule each warning cites (`RISK_KINDS`).
  - `AdviceCard`: 01 Load order (order and parent-link lines), 02 API recommendation (API and cost lines) and 03 Risks (every block and warning, blocks first), each with a chip and a tone. A line shows in one card only.
  - `AdviceRow` carries its rule IDs and its state, for the explanations.
- `advisor_page.py` keeps every INT-043 object name, button word and signal, so `tests/gui/test_advisor_page.py` runs unchanged:
  - A title row with the mark, the one-line description and Get advice as the page's one primary (moved out of the scenario card).
  - The advice side scrolls: heading, mode chip and summary; the decision summary as a grid with an icon per row; the three cards (`_AdviceCard`), each opening and closing with its own Show rule IDs; the API table inside card 02; Not checked inside Risks; the full table inside "All lines with rule IDs", closed by default; the draft-plan and export buttons as before.
  - `set_skin` repaints the icons and chips it draws itself.
- `shell.py` hands the page the window's skin and adds it to the pages where the Context pane steps aside.

## Interfaces

- `advisor_view`: `RISK_KINDS`, `API_WORDS`, `ApiChoice`, `DecisionView`, `AdviceCard`, `decision_view(advice, scenario)`, `advice_cards(advice, decision)`; new fields with defaults on `AdviceRow` (`rules`, `state`) and `AdviceView` (`decision`, `cards`).
- `advisor_page`: `WHAT_LINE`, `SHOW_RULES`, `HIDE_RULES`, `LINES_TITLE`, `AdvisorPage.set_skin(skin)` and `AdvisorPage.skin()`.

## Risks and how the tests cover them

- The summary disagreeing with the advice: `test_ui_advisor_decision.py` holds the summary's total requests against the cost line's number, and the per-object API against the API lines.
- A line lost or shown twice across the cards: a test counts every advice line into exactly one card.
- A router refusal breaking the page: `decision_view` is wrapped so the page still shows the lines without a summary. No test forces that refusal; it is a guard.
- Old flows breaking: `test_advisor_page.py` (advice on a worker, exports, edits clearing the advice) runs unchanged.
