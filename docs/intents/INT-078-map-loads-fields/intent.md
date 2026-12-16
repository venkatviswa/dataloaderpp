# INT-078: Map loads an object's fields itself

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §9.2, VAL-01, CON-04, CON-08, GUI-01
- **ADRs touched:** none
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none (one button on the Map title row, mockup 06's layout kept)
- **Screen:** Map: the target line and a Load fields button; pictures in `evidence/screenshots/`

## Why

Venkat's Dec 16 hand check (02:53Z to 02:57Z): Map showed no Account fields for an environment the header and the Environment Manager called connected and verified, and told him to sign in, though he had. The cause: Map opens the target from the metadata cache only (`target_connector(..., sign_in=False)`), and signing in or verifying never fetches describes. Fields were saved only when Quick Load's check, the connected Advisor, Validate with sign-in or `dlpp schema pull` fetched them. Any sign-in method behaves the same; the Salesforce CLI profile was not the cause. Venkat, Dec 16 03:05Z: "Yes, add both".

## Scope

- `ui/mapping_view.py`: `can_load_fields()` says whether Load fields can run and why not; `load_fields()` (blocking, called off the window's thread) opens the environment's saved sign-in read-only through the target port, checked against its binding (CON-04), fetches the object list and the picked object's describe into the metadata cache, then goes back to the cache-only session and describes again. It returns words like "Loaded Account's 64 fields from dlpp dev."
- The target line says what is true: an environment that is not bound yet says to verify it in Environments; an object whose fields are not saved says Load fields fetches them, read-only, and never says to sign in.
- `ui/mapping_page.py`: a Load fields button on the title row (existing `download` icon), shown only while an environment is picked, enabled when `can_load_fields()` allows it; it runs on a worker thread so the window stays responsive, shows "Loading…" while busy, and reports the result or the failure in the status bar.
- `core/schema.py`: the not-cached message names what is missing ("This object's fields aren't saved on this computer yet.") and leaves the way to fetch them to each surface; the CLI adds `dlpp schema pull`.

## Out of scope

- Fetching describes when an environment is verified, or in the background.
- Field-level refresh of an object that is already cached (`dlpp schema pull --refresh` does that).
- Any write to the org. Load fields reads describes only.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call in tests (fake target port).
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Yes, add both" (Dec 16, 03:05Z), with INT-079 Continue to Map; built after INT-075.
- The page stays cache-first: Load fields is the only request Map makes, and only on a click.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/schema.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/shell.py
- tests/unit/test_mapping_view.py
- src/dataloaderpp/ui/mapping_canvas.py
- tests/gui/test_map_load_fields.py
