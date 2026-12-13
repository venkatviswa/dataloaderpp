## What and why

<!-- One or two sentences. Name the intent (INT-NNN) or issue. -->

- Intent: INT-
- SPEC IDs:
- ADR added or changed:

## Evidence

- [ ] Failing test run before the change is pasted below (test names and failure line), or this PR says why tests could not fail first
- [ ] `bash scripts/check.sh` passes; each gate's result is listed below
- [ ] `ain close-intent INT-NNN` passes (Open questions answered; every changed file is in Files that change or Departures)
- [ ] `python scripts/ain/scan_secrets.py --base origin/main --head HEAD` finds nothing
- [ ] New or changed behavior has tests; no safety test under `tests/security/` was deleted or loosened
- [ ] No live or paid call was made, or the live run is described (org type, synthetic data only)
- [ ] UI change: screenshot with fake data beside its mockup
- [ ] Synthetic data only; no client names, real org IDs, tokens or record values anywhere in the diff
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated where affected
- [ ] No new dependency, or its license and allowed layer are in the ARCHITECTURE tech stack table

### Red run

```text
<paste>
```

### Gates

| Gate | Result |
|---|---|
| uv lock --check | |
| ruff check / format | |
| mypy | |
| lint-imports | |
| pytest (not live) with coverage | |
| model allowlist | |
| synthetic-data scan | |
| uv audit | |

## Not verified

<!-- Anything assumed, skipped or only tested with fakes. -->

## Scope

<!-- Copy the intent's Files that change and Departures lists, or write "as planned". -->

## Review

<!-- Three passes from docs/REVIEW.md. Tag each finding [Bugs], [Security] or [Spec]; Important only for breakage, leaks or a CLAUDE.md §4 rule; at most five nits. -->

- [Bugs]:
- [Security]:
- [Spec]:

Venkat's answers:

1. Is this the change the intent planned?
2. Is the risk acceptable?
