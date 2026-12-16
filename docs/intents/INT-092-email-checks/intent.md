# INT-092: Email checks

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-01, PREP-02, VAL-03, VAL-07, §7.2
- **ADRs touched:** none
- **Size:** about a day
- **Status:** done
- **Mockup:** Prepare review (Dec 16) page of the mockup canvas, boards 18 and 19; approved Dec 16

## Why

Venkat, Dec 16 (18:23Z): "add email validation as well here". Asked whether Validate should block or warn on a bad email, he answered "Block bad emails" (18:27Z). At 18:42Z: "Build all three".

## Scope

- `core/transforms.py`: a Check emails step (`normalize_email`, SPEC §7.2) on one or more columns: trims, lowercases the domain only by default or the whole address if picked, and finds bad addresses. If an address is bad: stop and show me, set those rows aside, or clear the address and keep the row. A blank cell is left as it is.
- `engines/emails.py`: what counts as bad, used by the step and by Validate: not exactly one @, nothing before the @, no dot after the @ (or a dot at either end of the domain), a space, or more than 80 characters after trimming.
- `engines/transforms.py`, `core/recipes.py`, `schemas/recipe.schema.json` (regenerated): the step runs, previews and saves like the other converting steps.
- Validate: an email field's value that is bad is a blocking check, "Email is not a valid address" (`bad_email`), in `engines/preflight.py`, `core/preflight.py`, the final pre-send check in `engines/serialization.py`, the Advisor's wording and `ui/validation_view.py`.
- `ui/prepare_view.py`: Check emails in the Values group and first in the suggestions for a column whose name contains "mail".

## Out of scope

- Checking that a domain exists or receives mail; no network call.
- Rules for one company's addresses (SPEC §7.2 keeps them separate).

## Constraints

- No new library. The local part is never lowercased unless the user picks the whole address (SPEC §7.2: local parts aren't always case-insensitive).
- Messages, diagnostics and saved state hold no address.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Block, not warn, in Validate (Venkat, 18:27Z). 80 characters is Salesforce's email field length.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/transforms.py
- src/dataloaderpp/core/recipes.py
- src/dataloaderpp/core/preflight.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/engines/emails.py
- src/dataloaderpp/engines/transforms.py
- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/engines/serialization.py
- src/dataloaderpp/schemas/recipe.schema.json
- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/validation_view.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- `tests/unit/test_core_preflight.py`: the count of row checks goes from 21 to 22 for `bad_email`.
- `tests/unit/test_core_transforms.py`: an example for `normalize_email`, the count of operations goes from 23 to 24, and Check emails joins the steps that take an error choice.
- `tests/unit/test_recipe_service.py`: the recipe with every step type gains a Check emails step (on a column that is blank by then, so the run's counts stay the same).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_email_checks.py | Good and bad addresses by each rule | No module |
| tests/unit/test_email_checks.py | Domain lowercased, local part kept; whole when picked | Unknown step refused |
| tests/unit/test_email_checks.py | Stop, set aside and clear choices | Unknown step refused |
| tests/unit/test_email_checks.py | Validate blocks a bad email on an email field | Row reads ready |
| tests/unit/test_email_checks.py | Final pre-send check refuses a bad email | Row sent |

## Done when

- [x] Check emails cleans and finds bad addresses in Prepare; Validate blocks them
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- `ui/prepare_page.py` did not change: the page already draws a choice with notes as radio buttons.
- The step's two settings for a bad address (`if_bad` and `on_error`) show as one choice of three in the editor, as the mockup draws it; "clear the address" saves as `if_bad: clear` with the stop choice.
- The preview's Result column in the mockup (tidied, fine) is not built: the preview shows the tidied value and sets bad rows apart with their reason, as other converting steps do.
