# INT-100: Map canvas lines that don't cross

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** MAP-01, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; a bug fix to the Connect view (INT-062)

## Why

Venkat's hand test, Dec 17. After Auto-suggest on Account, the Connect view's arrows ran from the columns on the left to fields listed alphabetically on the right, so most lines crossed each other and no single link could be followed. He asked for this fix ("Add both").

## Scope

- `ui/mapping_canvas.py`: the field list puts linked fields first, in the order of the columns that fill them, then the unlinked fields in their usual order; a search still filters both lists. Picking a link, or a column, draws its arrows on top in full color and fades every other arrow; with nothing picked, all arrows look as they do now.
- `ui/mapping_view.py` only if the order is easier to give from the presenter (Qt-free).

## Out of scope

- The Map table box and the rest of the page's look: that waits for the Import and Map cleanup on the mockup canvas.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Synthetic data only; no live Salesforce calls in tests.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_canvas.py
- src/dataloaderpp/ui/mapping_view.py
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Departures

- None. `ui/mapping_view.py` needed no change: the canvas orders the fields itself.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/gui/test_map_canvas_order.py | After linking columns in order A, B, C, the field list starts with A's, B's and C's fields in that order | Alphabetical |
| tests/gui/test_map_canvas_order.py | Picking a link fades the other arrows; picking nothing shows them all at full strength | No fade |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- Picked arrows are drawn last, so they sit on top of the faded ones.
