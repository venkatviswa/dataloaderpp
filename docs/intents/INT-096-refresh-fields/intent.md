# INT-096: Refresh fields on Map

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §9.2, MAP-01, CON-04, CON-08, GUI-01
- **ADRs touched:** none
- **Size:** half a day
- **Status:** in progress
- **Mockup:** none; a bug fix to Map's Load fields (INT-078)

## Why

Venkat's hand test, Dec 17 (02:16Z): "Load fields is disabled. Another bug?" He had added a custom field to Account in Setup and needed Map to see it. Once an object's fields are saved on this computer, Load fields turns off ("Account's fields are already saved on this computer."), and even when on it read the saved copy, so the app had no way to fetch a changed object again. `dlpp schema pull --refresh` could, but the screen couldn't.

## Scope

- `ui/mapping_view.py`: once the picked object's fields are saved, Load fields becomes Refresh fields. It fetches that object's fields again, read-only, through the environment's saved sign-in, and says how many fields are new. The mapping's links stay. Its tooltip says when the fields were saved.
- `ui/mapping_page.py`: the button reads "Refresh fields" with the saved copy's age in its tooltip, and the status line under the columns says how old the saved fields are.

## Out of scope

- Refreshing every object, or the object list (the CLI's `dlpp schema pull` does both).
- A link to a field that the refresh no longer finds stays and shows in the mapping's checks, as today.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Read-only: the refresh is the same describe call Load fields makes, with no write.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- None yet.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_mapping_view.py | With the fields saved, Refresh fields is on and fetches the object again | Off with "already saved" |
| tests/unit/test_mapping_view.py | A refresh keeps the links and names the new fields | No refresh |
| tests/gui/test_refresh_fields.py | The button reads Refresh fields with the saved copy's age | Reads Load fields, off |

## Done when

- [ ] Refresh fields fetches a saved object again and keeps the links
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
