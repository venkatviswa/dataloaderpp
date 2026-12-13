# Python engineering standards

The detail behind the contract in the repository's root `AGENTS.md`. The root file is loaded in every agent session, so it stays short; these files are read on demand.

## Files

| File | Covers |
|---|---|
| [language.md](language.md) | Typing, annotation semantics, exceptions, t-strings, standard library, style |
| [design.md](design.md) | Project structure, layering, idempotency, exceptions, retries, performance |
| [boundaries.md](boundaries.md) | Pydantic models, settings, HTTPX clients, logging and tracing |
| [testing.md](testing.md) | Test-first workflow, test layers, required scenarios, fixtures, isolation, coverage |
| [toolchain.md](toolchain.md) | uv, `pyproject.toml`, Ruff, mypy, enforcement, suppressions, size limits |
| [ci.md](ci.md) | CI pipeline, hooks, pre-merge checklist, supply chain, versions checked |
| [security.md](security.md) | Secrets, SQL, commands, paths, XML, archives, model input |
| [concurrency.md](concurrency.md) | Threads, asyncio, subinterpreters, free-threaded builds |
| [libraries.md](libraries.md) | Public API, `py.typed`, versioning, sibling-package dependencies |
| [anti-patterns.md](anti-patterns.md) | Lookup table of patterns to avoid |
| [references.md](references.md) | Official documentation links |
| [profile-a-cli.md](profile-a-cli.md) | Scripts and command-line tools: the CLI contract |
| [profile-d-desktop.md](profile-d-desktop.md) | PySide6 desktop applications |

## Adopting these in a repository

1. Copy `AGENTS.md` to the repository root and this folder to `docs/standards/`.
2. Fill in the **This repository** section at the end of `AGENTS.md`: the profile, the contract documents, the commands and the rules that must not break. Keep it short.
3. If the repository already has an `AGENTS.md`, keep its repo-specific rules in that final section and replace the rest.
4. Delete the profile files the repository does not use, and remove their rows from the table in `AGENTS.md`. Fewer files means less for an agent to consider.
5. Add the enforcement checks from [toolchain.md](toolchain.md#enforcement-make-the-rules-fail-the-build) that fit the profile.
6. For tools that read `CLAUDE.md` rather than `AGENTS.md`, add a one-line `CLAUDE.md` containing `@AGENTS.md`.

## Where the old sections went

This set replaces the single-file guide dated 2026-11-13.

| Old section | Now in |
|---|---|
| 0 Agent operating contract, 1 Discovery and planning, 14 Response format | `AGENTS.md` |
| 2 Type hints, 3 Syntax and standard library | [language.md](language.md) |
| 4 Project structure, 7.1 to 7.2 Design, 8.1 and 8.3 Errors and retries, 12 Performance | [design.md](design.md) |
| 4.1 Toolchain, 4.3 Bootstrap recipes, 5 uv | [toolchain.md](toolchain.md) |
| 4.2 Profiles | `AGENTS.md` (table) and each profile file |
| 6 Testing | [testing.md](testing.md) |
| 7.3 Pydantic, 7.4 HTTPX, 8.2 and 8.4 Logging and tracing | [boundaries.md](boundaries.md) |
| 9 Concurrency | [concurrency.md](concurrency.md) |
| 10 Data engineering | profile-c-data.md (removed in this repository) |
| 11 Security | [security.md](security.md) |
| 11.1 Supply chain, 13 CI and review gates | [ci.md](ci.md) |
| 15 Anti-patterns | [anti-patterns.md](anti-patterns.md) |
| 16 Profile D | [profile-d-desktop.md](profile-d-desktop.md) |

In this repository, profiles B, C and E were removed at adoption (step 4); only A (CLI) and D (desktop) apply.
| 17 References | [references.md](references.md) |

## What is new since the single-file guide

- A short core contract with **when to stop and ask**, and a rule against silencing checks.
- **Enforcement:** which lint rule, import contract or test backs each prose rule ([toolchain.md](toolchain.md)).
- **Suppressions policy** and **size limits** ([toolchain.md](toolchain.md)).
- **The CLI contract:** exit codes, streams, `--json`, no prompts ([profile-a-cli.md](profile-a-cli.md)).
- **Profile E** for MCP servers, agent tools and model-calling applications.
- **Libraries:** `py.typed`, versioning, deprecation and sibling-package dependencies.
- **asyncio rules** ([concurrency.md](concurrency.md)); fuller service and data profiles.
- Security additions: XML, archives, outbound URLs, scan findings.
- A dated **versions checked** table in place of version numbers scattered through the text ([ci.md](ci.md)).
