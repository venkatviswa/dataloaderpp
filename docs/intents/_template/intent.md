# INT-NNN: <title>

- **Release:** X.Y.Z (<slug>)
- **SPEC IDs:** <for example CON-08, AC-36>
- **ADRs touched:** <ADR-00NN or none>
- **Size:** one or two days part-time; split into a and b if it adds more than two modules
- **Status:** planned | in progress | done
- **Mockup:** <docs/diagrams/mockups/NN-name.png, UI intents only>

## Why

One or two sentences: what this makes possible for the user, in their words.

## Scope

- In: <each module, command or screen by name; never "and the rest">
- Out: <what is deferred, and to which intent>

## Decisions made before starting

Answers to every open question this intent needs (limits, formats, what a term means, what belongs here). If SPEC leaves one open and it is not answered here, stop and ask.

## Guardrails

- Rules from CLAUDE.md §4 that this intent is most likely to touch.
- Tests that must not change: <list>. Assertions that may change, and why: <list or none>.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| | | |

## Done when

- [ ] <concrete, checkable outcome, a number where possible>
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
