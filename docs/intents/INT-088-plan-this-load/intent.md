# INT-088: Plan this load

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** CLI-05, QL-03, §11.2, AC-06, AC-11, AC-24, GUI-04
- **ADRs touched:** none
- **Size:** about a day
- **Status:** planned
- **Mockup:** step-flow page of the mockup canvas (drawn Dec 16; the build waits for Venkat's OK)

## Why

Venkat, Dec 16 (15:29Z): "Same way validate to load?" Today the app can't send a mapped and validated table; the user guide sends people to `dlpp plan create` for that. Quick Load starts from a file instead.

## Scope

- Continue to Load from Validate opens Load with the validated table and the saved mapping version picked, in a Plan this load panel: object, operation, key, row counts, the API the router picks and why.
- Approval by typing, reusing Quick Load's approval screen, then Run through the same runner as `dlpp run` (INT-066), with the mapping version pinned (INT-068).
- Nothing is sent before the typed approval. Excluded rows are not sent and stay listed in the manifest.
- After INT-086 to INT-088: the README and user docs screenshots refreshed for the new step screens (Venkat, Dec 16: "Can we update Readme with screenshots as well once it's built").

## Out of scope

- A live run against an org, which is Venkat's (with INT-046).
- Changes to the plan format or the runner.

## Constraints

- No new library and no new icon file. Synthetic data only. No Salesforce call in tests.
- Every gate Quick Load keeps stays: plan hash, approval bound to the hash, production read-only by default.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Reuse Quick Load's approval screen rather than drawing a new one (Venkat, "All three", Dec 16).

## Open questions

- [ ] Venkat's OK on the step-flow mockups.

## Done when

- [ ] Continue to Load opens the plan panel with the validated table and mapping picked.
- [ ] Typed approval then Run sends through the same runner, and nothing is sent without it.
- [ ] README and user docs screenshots match the new screens.
