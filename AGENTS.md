# Python 3.14 engineering standards for coding agents

> **Runtime:** CPython 3.14 · **Project and dependencies:** `uv` · **Tests:** `pytest`, test-first
> **Quality:** Ruff, mypy, pytest-cov, Pydantic at boundaries · **Reviewed:** 2026-11-22

This file is the contract. It is short on purpose, because it is loaded in every session.
The detail lives in `docs/standards/`; read only the files the task needs (see
[What to read when](#what-to-read-when)). When instructions conflict, follow
higher-priority security, legal, platform and user requirements, and report the conflict
instead of silently overriding a safeguard.

## MUST

1. **Inspect before modifying.** Read `README`, `pyproject.toml`, `.python-version`, `uv.lock`, the CI workflows, the relevant modules and tests, and the repo rules at the end of this file. Note the public interfaces, error types, data formats, persistence, network calls, auth boundaries and side effects.
2. **Define expected behavior first:** acceptance criteria, input/output contracts, error behavior and compatibility constraints, before editing implementation code.
3. **Test first.** Write or update a meaningful failing `pytest` test before a behavior change, and confirm it fails for the expected reason. Document any exception (for example, a one-line documentation fix).
4. **Work in small, reviewable steps.** Make the smallest coherent change. Preserve public API signatures, CLI flags, file formats, database semantics and existing integrations unless asked to change them, and do not restructure an established repo without a reason.
5. **Use Python 3.14 idioms:** type hints on all public APIs, modern collections and generics, native deferred annotations.
6. **Use `uv` exclusively.** Preserve `uv.lock`; `uv run` for tools and tests, `uv build` for artifacts, `uv audit` for dependency reviews.
7. **Enforce the quality baseline:** Ruff (lint and format), `pytest` + `pytest-cov` (behavior and branch coverage), mypy or the repo's checker (types), Pydantic (schemas at untrusted boundaries).
8. **Run verification:** affected tests, the full fast suite when feasible, Ruff lint and format check, type checks and relevant builds. State what was and was not run.
9. **Protect data and systems.** Never expose secrets, disable authorization, weaken allowlists or perform unapproved live writes. Treat generated and external data as untrusted.
10. **Make failures legible:** actionable errors, structured logs with context, explicit timeouts, bounded retries, deterministic recovery.
11. **Report evidence** in the [report format](#report-format-after-a-coding-task) below.
12. **Stop and ask when stuck.** See [When to stop](#when-to-stop).
13. **Write decisions down.** A deviation from the spec, or a judgement call a reviewer would want to see, goes in the decision log or an ADR in the same change.
14. **Move the docs with the code:** the README, the changelog and the matching guide, in the same change.

## MUST NOT

- Implement a behavioral change without first attempting a test that demonstrates it, then add a passing test afterward and call that TDD.
- Alter or delete tests solely to hide a regression; change expected results only when a revised requirement justifies them.
- **Silence a check to get to green.** No `# noqa`, `# type: ignore`, `# pragma: no cover`, `pytest.mark.skip`/`xfail`, `--no-verify` or disabled CI step without a specific rule code, a one-line reason and, where it is temporary, an owner. See [toolchain](docs/standards/toolchain.md#suppressions).
- Mix `pip`, Poetry, Conda or global installs into a project managed with `uv`.
- Treat static annotations, Pydantic validation, Ruff, tests and dependency audits as substitutes for one another: they address different risks.
- Add Streamlit, FastAPI, Typer, MLflow, OpenTelemetry, Sentry or other optional tools to a project by default.
- Add `from __future__ import annotations` to new Python-3.14-only code, or quote forward references, without a documented interoperability reason.
- Use `Any`, untyped `dict` objects, broad `except Exception` or global mutable state to bypass a design issue without a narrow, documented justification.
- Assume t-strings automatically sanitize SQL, HTML, shell commands or LLM prompts.
- Assume threads, subinterpreters and a free-threaded Python build are interchangeable.
- Access production services, change schema, delete files or bulk-update records without explicit permission and safeguards.
- Rewrite history, force-push, commit generated files or sweep unrelated changes into a commit.
- Mark a task complete with broken tests, unreviewed dependency changes, hidden environmental failures or unverified claims.

## When to stop

Stop, report what you found and wait for direction when any of these is true:

- **Three failed attempts at the same fix.** A fourth guess is rarely better than the third.
- **A safeguard is in the way.** An allowlist, a permission check, a failing security or isolation test, or a scan finding. Do not loosen it; report it as a blocker.
- **The requirement is ambiguous in a way that changes the design**, or the request contradicts the spec, the tests or this file.
- **The change would be destructive or hard to reverse**: deleting data, migrating a schema, changing a public interface, removing a dependency others rely on.
- **The environment is broken**: missing credentials, no network for a required check, a tool that is not installed. Classify it as blocked; do not work around it.

For small gaps, prefer the safest compatible implementation and document the assumption. Do not invent requirements.

## Before you code

For a nontrivial task, write a short plan:

1. Current behavior and observed failure.
2. Desired behavior and acceptance criteria.
3. Test cases that will demonstrate correctness.
4. Smallest implementation boundary and files to modify.
5. Rollback, compatibility and security considerations.
6. Verification commands and external dependencies.

## Definition of done

A change is complete only when: acceptance criteria are met; tests fail-before and pass-after where applicable; relevant error and boundary cases are covered; format, lint and types pass; build or package checks pass when affected; no unrelated behavior changes remain; documentation and lockfile are updated; and any unrun checks are explicitly disclosed.

## Pick one profile

Identify the repository's profile first. **Do not install the whole catalog.** If you add an optional tool, explain its use case, dependency footprint, operational cost and smallest feasible integration.

| Profile | For | Read |
|---|---|---|
| A | Scripts, batch utilities and CLI applications | [profile-a-cli](docs/standards/profile-a-cli.md) |
| D | PySide6 desktop applications | [profile-d-desktop](docs/standards/profile-d-desktop.md) |

A package that other projects import also follows [libraries](docs/standards/libraries.md), whatever its profile.

## What to read when

Search the file for the topic and read only those lines. Do not load every file.

| You are about to | Read |
|---|---|
| Write or review Python source: typing, annotations, syntax, style | [language](docs/standards/language.md) |
| Add a module or a layer, handle errors, retry, or optimize | [design](docs/standards/design.md) |
| Validate input, read configuration, call HTTP, or log | [boundaries](docs/standards/boundaries.md) |
| Write or change a test | [testing](docs/standards/testing.md) |
| Bootstrap a repo, add a dependency, or change `pyproject.toml` | [toolchain](docs/standards/toolchain.md) |
| Change CI or hooks, or prepare a merge | [ci](docs/standards/ci.md) |
| Handle secrets, paths, subprocesses, SQL, XML or model output | [security](docs/standards/security.md) |
| Add threads, asyncio, subinterpreters or process pools | [concurrency](docs/standards/concurrency.md) |
| Publish a package, change a public API, or depend on a sibling package | [libraries](docs/standards/libraries.md) |
| Check whether a pattern is discouraged | [anti-patterns](docs/standards/anti-patterns.md) |
| Confirm an API, version or flag | [references](docs/standards/references.md) |

## Report format after a coding task

Return a concise, factual report containing:

1. **Outcome:** what behavior changed and why.
2. **Files:** paths of modified and new files, and public interfaces impacted.
3. **Test-first evidence:** which test demonstrated the original failure, what failed, and what passes afterward.
4. **Verification:** exact commands run and their results, distinguishing local and unit from live and sandbox integration.
5. **Dependency and build impact:** whether `pyproject.toml`, `uv.lock`, package artifacts, `uv audit` results or environment requirements changed.
6. **Safety and compatibility:** side effects, feature flags, migration implications, security controls and rollback behavior.
7. **Remaining limitations:** anything assumed, unverified, skipped, blocked or deferred.

Never write "all tests pass" if only targeted tests ran. Never call a mocked API test proof of a live API integration. Never conceal a failed check by leaving it out of the report. Do not claim a test passed unless it was executed and passed.

## This repository

- **Profile:** D (PySide6 desktop) for `src/dataloaderpp/ui/`, plus A (CLI) for `src/dataloaderpp/cli/`. Everything else is library code shared by both clients and follows the core rules.
- **Contract documents:** `docs/SPEC.md` (requirement IDs such as CON-08, ADV-04, AC-35), `docs/ARCHITECTURE.md`, `docs/TEST_PLAN.md`, `docs/adr/`, `docs/THREAT_MODEL.md`, `docs/SUPPORT_MATRIX.md`, and `BUILD_PLAN.md` for the intent being built.
- **Commands:** full gate `bash scripts/check.sh` (added in INT-001: tests with coverage, ruff check and format, mypy, lint-imports, `uv lock --check`, model allowlist check, synthetic-data scan, `uv audit`). Fast loop: `uv run pytest tests/unit/<area> -q -x --tb=short`.
- **Rules that must not break** (each backed by a test named in `docs/TEST_PLAN.md`):
  - No Salesforce write without an approval record bound to the exact plan hash (CLI-05, AC-11).
  - Every connection verifies org ID and user against the environment binding before any call; a mismatch blocks (CON-04, ENV-12).
  - A production load needs the production acknowledgement and the plan's short code (REL-02, INT-148); an environment set to read-only refuses every load.
  - No password, security token or secret in any UI field, CLI argument, settings key, log line or workspace file (CON-03, CON-13, CLI-08).
  - `core`, `engines` and `application` never import PySide6, HTTPX or `connectors`; `cli` never imports PySide6 (import-linter).
  - The Load Advisor and every other advice path is read-only (ADV-09).
  - Strict privacy mode loads only an approved masked table, never to production or a Developer Edition, and exports nothing else (REL-03, INT-143, INT-151).
  - Synthetic data only in code, tests, fixtures and docs; no model off the allowlist, and no Chinese-origin models (STD-06–08).
- **Exceptions to these standards:**
  - CLI exit codes: Profile A's 0–4 scheme is extended, because CLI-07 needs distinct codes for validation blocked, privacy gate blocked, identity mismatch, budget blocked, partial and unknown outcome. The final table is set in INT-008 with an ADR; 0, 2 and 4 keep their Profile A meaning.
  - Python 3.14 minimum depends on PySide6 shipping 3.14 wheels on both targets (SPEC [S29]). If the INT-002 spike shows they are missing, record the decision in an ADR; never drop the floor silently.
