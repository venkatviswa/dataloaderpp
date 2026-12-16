# INT-074: Visual refinements before the MVP design freeze

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none
- **Screen:** page titles on every page, the tile counts on Jobs and Validate, supporting text everywhere (Load Advisor first), and Quick Load's Approve and run step; pictures in `evidence/screenshots/`

## Why

The Dec 15 outside review of 19b96a9 (`docs/delivery/review-2026-12-15-execution.md`, finding 7) suggested four visual refinements before the MVP design is frozen. This intent takes three of them: bigger page titles and key numbers, more readable secondary text (Load Advisor first), and the Quick Load approval in two balanced columns with a clear execution summary. The fourth, grid density, is INT-075. Venkat asked for the review's findings to be built as intents once the existing set was done (Dec 15, 19:48Z), in this order (20:08Z, "Yes, that order").

## Scope

- `ui/design/tokens.py`: page titles 24 to 28 px; a new `metric` role at 28 px for key numbers; supporting text 12 to 13 px. The rest of the type scale is unchanged.
- `ui/skins.py`: the `metric` rule; `small` labels use the supporting size, so every note and caption reads at 13 px.
- `ui/jobs_page.py`, `ui/validation_page.py`: the tile counts use `metric`.
- `ui/quick_load_view.py`: `ApprovalView.execution`, one plain sentence on what Run does ("Insert 2 Account rows into NW UAT with REST Collections, in about 1 request.").
- `ui/quick_load_page.py`: Approve and run opens with that sentence, then two equal columns: the load summary and its settings on the left; the safeguards, any warnings and the approval (the typed code, then Run, then the note that closing the app won't stop the job) on the right.

## Out of scope

- Grid density (INT-075).
- Colors: the muted color already passes 4.5:1 in every skin.
- Other pages' layout.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call in tests.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Some good feedback to break into intents. Once the existing set is done" (Dec 15, 19:48Z); "Yes, that order" (20:08Z).

## Open questions

- None. The sizes are a suggestion from the review; Venkat can ask for others when he looks at the pictures.

## Files that change

- src/dataloaderpp/ui/design/tokens.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/ui/quick_load_page.py
- tests/gui/test_visual_refinements.py
- tests/unit/test_ui_design_tokens.py
- tests/unit/test_ui_quick_load_view.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_design_tokens.py | the scale is 28, 28, 18, 16, 14, 13, 13, 12 px; a 28 px title at a 14 pt body; a `metric` role | 24 px titles, 12 px supporting text, no `metric` |
| tests/unit/test_ui_quick_load_view.py | the approval's execution sentence | no `execution` |
| tests/gui/test_visual_refinements.py | the Jobs title and tile counts at the new sizes; the Advisor's notes at 13 px; the approval in two balanced columns under the sentence, with the typed code and Run on the right; load settings at 13 px | the old sizes; one stacked column with no sentence |

## Done when

- [x] Page titles and key numbers are bigger
- [x] Supporting text reads at 13 px, the Load Advisor's included
- [x] The Quick Load approval is two balanced columns under one execution sentence
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
