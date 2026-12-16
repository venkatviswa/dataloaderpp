# INT-046: MVP acceptance and preview builds

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** REL-04, REL-05, CLI-16, AC subset in SPEC §16.2
- **ADRs touched:** none
- **Size:** about a day, most of it Venkat's live run
- **Status:** planned
- **Mockup:** none

## Why

The MVP is done when a real load works end to end on a Salesforce org that holds no client data, and when there are preview builds a person can install on Windows and macOS.

## Scope

- A synthetic end-to-end run on a Developer Edition or scratch org, run by Venkat.
- Unsigned preview bundles for Windows and macOS with checksums, each holding the windowed app and the console `dlpp` (CLI-16).
- README and CHANGELOG describe a loader, not a masking tool.
- The release checklist in RELEASE.md, done.

## Out of scope

- Signed builds (a signing certificate is Venkat's call before 1.0).
- The packaged smoke test and headless CLI journey, which are INT-049.

## Constraints

- Synthetic data only. No client org.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The live run is Venkat's.

## Open questions

- None.

## Done when

- [ ] Venkat's synthetic end-to-end run on a Developer Edition or scratch org passes.
- [ ] Preview bundles for both targets exist with checksums.
- [ ] RELEASE.md checklist done.
