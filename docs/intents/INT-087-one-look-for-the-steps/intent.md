# INT-087: One look for the steps

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.2, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** planned
- **Mockup:** step-flow page of the mockup canvas (drawn Dec 16; the build waits for Venkat's OK)

## Why

Venkat, Dec 16 (15:29Z): "can you tighten up the screens and transition clearly with respect to the icons , tool tips and the wizard should all be consistent." Today the strip shows plain circles with no icons, Import and Load use different icons on the rail and on their page titles, and the Import and Profile rail buttons open the same page.

## Scope

- The step strip shows each step's rail icon and number, done steps with a check, the next step marked, and one "here" mark for the page that is open, in the approved mockup's pill style.
- One name per step across the rail tooltip, the strip, the page title and the Continue button: Import, Profile, Prepare, Map, Validate, Load.
- One icon per step on the rail, the strip and the page title, from the bundled set only: Load uses `upload`; Import uses one icon everywhere (`file-text`).
- Each step's tooltip says the same thing everywhere: "Step N of 6: Name", then what it does.

## Out of scope

- Continue buttons (INT-086) and the Load page's plan panel (INT-088).
- New icon files.

## Constraints

- No new library and no new icon file. Synthetic data only.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The app follows the approved mockup's step look, with bundled icons only (Venkat, "All three", Dec 16).

## Open questions

- [ ] Venkat's OK on the step-flow mockups.

## Done when

- [ ] Rail, strip, title and Continue use the same name and icon for every step.
- [ ] The strip shows icons and numbers with one "here" mark.
