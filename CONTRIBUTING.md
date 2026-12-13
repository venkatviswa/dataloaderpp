# Contributing

Thanks for helping. DataLoader++ is built in small, tested steps called intents; this guide explains how a change gets in.

## Before you start

- Read [AGENTS.md](AGENTS.md) (coding standards and this repository's rules) and the part of [docs/SPEC.md](docs/SPEC.md) your change touches.
- For anything bigger than a fix, open an issue first. New ideas go to [docs/intents/BACKLOG.md](docs/intents/BACKLOG.md) through a pull request; they become intents only when the maintainer moves them into SPEC and BUILD_PLAN.
- Use synthetic data only, in code, tests, issues and screenshots. Never attach client data, real org IDs or tokens.

## Setup

```bash
uv sync --frozen
bash scripts/check.sh
```

Python 3.14 and uv are required. Use `uv add` for dependencies, never pip, and commit `uv.lock`.

## Making a change

1. Branch from the current release branch (`build/X.Y.Z-slug`) or from `main` for docs.
2. Write the failing test first and keep its output; the pull request template asks for it.
3. Keep the change to one intent or one fix. Update ARCHITECTURE, TEST_PLAN, the intent ledger and CHANGELOG Unreleased in the same pull request when they are affected.
4. Run the full gate. A pull request with a failing gate, a weakened safety test or a silenced check is not merged.
5. A change that makes or reverses a design decision adds an ADR (`docs/adr/`, next free number).

## Safety tests

Tests under `tests/security/` and the import-linter contracts protect users' orgs and data. They are never deleted or loosened to make a change pass. If one must move, the pull request names the replacement and shows it covers the same case.

## Licensing

By contributing you agree that your contribution is licensed under the Apache License 2.0. Add a new third-party dependency only with its license noted in docs/ARCHITECTURE.md.

## Conduct

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
