# INT-NNN: <title>

- **Release:** X.Y.Z (<slug>)
- **SPEC IDs:** <for example CON-08, AC-36>
- **ADRs touched:** <ADR-00NN or none>
- **Size:** one or two days part-time; split into a and b if it adds more than two modules
- **Status:** planned | in progress | done
- **Mockup:** <docs/diagrams/mockups/NN-name.png, UI intents only>

## Why

<One or two sentences: what this makes possible for the user, in their words.>

## Scope

- <Each module, command or screen by name; never "and the rest".>

## Out of scope

- <What is deferred, and to which intent or the backlog.>

## Constraints

- <Non-negotiables for this intent: platforms, performance, privacy, dependencies, compatibility.>
- <Rules from CLAUDE.md §4 that this intent is most likely to touch.>
- Tests that must not change: <list or none>. Assertions that may change, and why: <list or none>.

## Decisions made before starting

<Answers to every open question this intent needs (limits, formats, what a term means, what belongs here). If SPEC leaves one open and it is not answered here, stop and ask.>

## Open questions

<!-- Tick a box once the question is answered and write the answer after it. `ain close-intent` blocks while a box is unticked. Write "- None." if there are none. -->

- [ ] <question>

## Files that change

<!-- One path or glob per bullet, no prose. `ain close-intent` checks the intent's commit against this list; docs/, CHANGELOG.md, BUILD_PLAN.md and README.md are always allowed. Delete this section to skip the check for this intent. -->

- <src/dataloaderpp/module.py>
- <tests/unit/test_module.py>

## Departures

<!-- Files the commit had to touch that the list above didn't name, one bullet each with the reason: "- `path`: why". Keep "- None." if the plan held. -->

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| <file> | <case> | <failure> |

## Done when

- [ ] <concrete, checkable outcome, a number where possible>
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
