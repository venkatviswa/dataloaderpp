# Review standard

How to review a change in this project, whether the reviewer is a person or an agent. Evidence before opinions: quote the line, the test or the output behind each finding.

## Three passes

Read the diff three times and tag each finding with its pass:

- **[Bugs]**: logic errors, broken edge cases, regressions, a test that can't fail.
- **[Security]**: injection, missing checks on input, secrets or customer data in code, logs, output or fixtures, a live call where a fake belongs.
- **[Spec]**: the change matches the intent's Scope, Out of scope, Constraints and Files that change, the SPEC IDs it names, and the rules in CLAUDE.md §4.

## What Important means

Mark a finding Important only when it would break behavior, leak data or break a rule in CLAUDE.md §4. Everything else, style and naming included, is a nit.

## Keep it short

Report at most five nits; give the rest as a count. Skip anything the gate already enforces (formatting, lint, types, coverage) and generated files.

## The person who approves

Findings inform the owner; they don't approve or block a change on their own. The owner answers two questions before merging or releasing:

1. Is this the change the intent planned?
2. Is the risk acceptable?

Read line by line only where a mistake would be costly: security, data handling, money, anything that writes to a live system.

---

Adapted from `REVIEW.md` in github.com/bashebr/ai-native-sdlc (MIT License, Copyright (c) 2026 AI-Native SDLC contributors). ain-kit keeps this file current on `ain init --update`; delete it to stop using it.
