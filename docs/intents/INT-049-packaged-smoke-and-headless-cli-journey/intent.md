# INT-049: Packaged smoke and headless CLI journey

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-06, GUI-07, CLI-15, CLI-16, CLI-17, AC-39, AC-40
- **ADRs touched:** none
- **Size:** one or two days part-time, with a live part run by Venkat
- **Status:** planned
- **Mockup:** none

## Why

A person with only the command line installed can do the whole job, and the installed app starts and draws its screens on a real Windows and macOS machine.

## Scope

- On a machine with only the CLI installed (no PySide6), the AC-39 journey passes: create a client, environment and workspace, sign in with delegated `sf` CLI to a Developer Edition or scratch org, verify, import, map from a file, validate, plan, approve by typed confirmation and run a synthetic load, with documented exit codes at each step. The live part is run by Venkat.
- The installed Windows `dlpp.exe` writes to the terminal and the macOS `dlpp` runs from its documented path.
- Every MVP workbench step has a CLI or file-based path (CLI-15).
- The packaged smoke test (GUI-07) passes on the INT-046 preview builds on a real display on each target, automated where a runner allows and otherwise as the RELEASE.md checklist with evidence saved.
- The six GUI-06 screenshot comparisons match in light and dark themes within tolerance on Linux offscreen. AC-40 holds for the MVP screens.

## Out of scope

- Building the preview bundles themselves, which is INT-046.

## Constraints

- Synthetic data only. No client org.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- The live part and the runs on real Windows and macOS machines are Venkat's.

## Open questions

- None.

## Done when

- [ ] The AC-39 journey passes with the CLI alone.
- [ ] The packaged smoke test passes on both targets.
- [ ] The GUI-06 screenshot comparisons match.
