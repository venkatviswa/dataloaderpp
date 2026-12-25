# Lessons from the MVP build

Written Dec 17, 2026, after the first hand test of the whole journey on a live Developer Edition org. It looks back on how the MVP (0.1.0 to 0.4.0) was built, and sets out how 0.5.0 (Privacy studio when this was written; drop-off chart, MCP server and test data since the Dec 25 release order) will be run differently.

## What happened

The MVP was planned as 49 intents (INT-001 to INT-049). It finished at 102: 53 more, counted from the intent folders.

| Kind | Intents | Count | Why it was added |
|---|---|---|---|
| UI redesign and polish | 054 to 065, 073, 074, 075, 080, 086, 087, 089 | 19 | Screens were designed one at a time, after the engine was built. Seeing them side by side, and then together as one journey, led to a redesign and a design system. |
| Scope added mid-build | 050 to 053, 077, 081 to 085, 090 to 092 | 13 | Good ideas that came up while building (Parquet import, streaming recipes, settings, help, shortcuts, the encoding picker, the step editor, filter builder and email checks). Each was worth having, but none was in the milestone it landed in. |
| Gaps between steps | 066, 068 to 072, 076, 078, 079, 088 | 10 | Each step worked alone, but the hand-off to the next step was missing or wrong: a plan to run, a pinned mapping version, final checks before sending, fields not loaded on Map, no way on from Prepare. |
| Platform fixes | 067 | 1 | Windows and macOS gate failures. |
| Hand-test bugs | 093 to 102 | 10 | Found in one evening of clicking through the real app against a live org. Nearly all sat at the joins between steps (Import into the open workspace, Map without a recipe, Continue buttons left off, a stale Validate run handed to Load, Load results not shown, Help unreadable in dark mode). |

The intent-based build itself worked: every change had a written goal, a red run, tests and a record. The trouble was in what the intents described and when the whole was tested. Intents described screens and engine pieces, not journeys, and the journey was first clicked through end to end only after 92 intents were done.

## Lessons

1. **Build a connected click-through prototype first.** Before the engine, build every screen wired together with made-up data, so the whole journey can be clicked from Import to Load. Approve the journey, not one screen at a time. (Venkat's point: approving single screens didn't show how they fit together; a connected prototype would have.) Most of the redesign and step-gap intents above would have been found in the prototype, when changes were cheap.
2. **Write each milestone as user journeys.** A milestone is "a user can take a CSV of accounts, clean it, map it and insert it", not "the Map screen". Each milestone ends with a GUI click-through test that drives that journey in the real window.
3. **Test against real metadata early.** Check mapping and validation against a real `describe` (state and country picklists, required fields, field types), and do a live Developer Edition load at the first connected milestone (0.3.0), not at the end.
4. **Hand test at every milestone.** One evening of hand testing found 10 bugs the automated suite missed, because the suite tested each step on its own. A short hand test at each milestone keeps the joins honest.
5. **Freeze scope per milestone.** New ideas go to BACKLOG.md and are planned into a later milestone. A milestone only gains an intent if its own journey can't be finished without it.

## How we'll run 0.5.0

- **Journeys first.** Write the milestone as two or three journeys, for example: "find the personal data in a file, choose a masking policy, preview the masked file, and export it"; "load a masked file and see the privacy gate stop an unmasked column".
- **Click-through prototype.** Build the Privacy screens wired into the existing steps with made-up data, and get Venkat's OK on the whole journey before any detection or masking engine work starts.
- **Intents follow the journeys.** Each intent names the journey step it serves. The intents that join steps (prototype screen to engine, Mask to Validate, Mask to Load) are planned up front, not found later.
- **GUI journey test per journey.** Each journey gets a pytest-qt test that clicks through it in the real window, written red before the engine work and green at the end.
- **Real data shapes.** Test with the synthetic test-data files that look like real exports, and run the privacy gate against a live Developer Edition load before the milestone closes.
- **Hand test before the tag.** Venkat hand tests the journeys before 0.5.0 is tagged, and fixes from that test land before the tag.
- **Scope frozen.** Ideas that come up during 0.5.0 go to the backlog unless a journey can't finish without them.
