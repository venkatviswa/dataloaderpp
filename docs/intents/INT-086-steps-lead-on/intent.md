# INT-086: Steps lead on

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01, GUI-04
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** planned
- **Mockup:** step-flow page of the mockup canvas (drawn Dec 16; the build waits for Venkat's OK)

## Why

Venkat, Dec 16 (15:29Z): "So once mapping is done there is no continuity to validate screen ? Same way validate to load?" Only Prepare has a Continue button today; Map has none, and Validate's "Go to load" is always off. He chose all three proposed intents ("All three", 15:48Z).

## Scope

- Every step page has a Continue button in the same place, naming the next step: Import to Profile, Profile to Prepare, Prepare to Map (the INT-079 button moves to the shared place), Map to Validate, Validate to Load.
- Continue stays off until the step is done, and its tooltip says what is left, in one line.
- Validate's always-off "Go to load" becomes Continue to Load, on when no row is blocked (excluded rows go to the manifest).
- The step strip stays clickable and every step opens. A step whose earlier work is missing opens with a one-line note naming what is missing and a button to that step.
- Continue keeps the workspace and the table that is open.

## Out of scope

- The strip's look, icons and names (INT-087).
- What the Load page does with the validated table (INT-088).

## Constraints

- No new library and no new icon file. Synthetic data only. No Salesforce call.
- No button sends rows or approves a load.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Every step stays open, like the rail; a missing step gets a note and a button, not a lock (Venkat, "All three", Dec 16).
- Mockups first; the screens are held until Venkat says they look right.

## Open questions

- [ ] Venkat's OK on the step-flow mockups.

## Done when

- [ ] Each of the five step pages leads to the next with one Continue button in the same place.
- [ ] Continue is off with a reason until its step is done.
- [ ] A step opened early shows what is missing and a button to it.
