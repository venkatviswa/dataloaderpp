# DataLoader++

> Explore. Prepare. Protect. Validate. Migrate.

DataLoader++ is a local-first, open-source desktop app and command-line tool for getting data into Salesforce safely. You import CSV or Excel files, profile and clean them, map them to Salesforce fields, check them against the target org, and load them through a plan you approve. Every connection is verified against the org you meant, production is read-only by default, and nothing is written without an approval tied to the exact plan.

**Status:** pre-release. The first release track is the loader-first MVP (0.1.0 to 0.4.0). Masking and the privacy studio follow in V1. Until then, DataLoader++ is a loader and data-prep tool, not an anonymization tool.

## Who it's for

- **Salesforce administrators** who load and fix data with Data Loader or spreadsheets and want fewer failed rows.
- **Consultants** who work across many client orgs and need each client's environments, credentials and files kept apart.
- **QA and release teams** who need repeatable, scripted loads in sandboxes from the `dlpp` CLI.

## Quickstart

> Placeholder. The first runnable build is 0.2.0 (offline studio).

```bash
uv sync --frozen
uv run dataloaderpp          # desktop app
uv run dlpp --help           # command line
```

Requirements: Python 3.14, uv, Windows 11 x64 or macOS on Apple Silicon. Connected features need a Salesforce org you are allowed to use and either the Salesforce CLI (`sf`) signed in to it or an External Client App installed by its admin.

Files: CSV, Excel (.xlsx) and Parquet. For CSV, UTF-8 is recommended and is the default; UTF-16, cp1252 (Excel's Windows CSV) and Latin-1 also work. Data in any language is fine; the app's own text is English only in V1.

Built with Python 3.14, PySide6, Polars and DuckDB (details in [ARCHITECTURE](docs/ARCHITECTURE.md#tech-stack)).

## Docs map

| Document | What it holds | Read it when |
|---|---|---|
| [CLAUDE.md](CLAUDE.md) | Build brief for coding agents: workflow, context hygiene, rules never relaxed, git and release flow | You (or an agent) start a build session |
| [AGENTS.md](AGENTS.md) | Python 3.14 coding standards core and this repository's rules | You write or review code |
| [docs/standards/](docs/standards/README.md) | Standards topic files (profiles A and D) | AGENTS.md points you to one |
| [docs/SPEC.md](docs/SPEC.md) | Product and technical specification with requirement IDs, decisions and roadmap | You need the "what" and "why" of a feature |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, modules, boundaries, data model, tech stack | You add a module or a dependency |
| [docs/TEST_PLAN.md](docs/TEST_PLAN.md) | Test layers, fixtures, tests per module, gates | You write tests or check coverage |
| [docs/adr/](docs/adr/README.md) | Architecture decision records | You change a design decision |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Threats, controls and the tests that prove them | You touch sign-in, storage, logging or writes |
| [docs/SUPPORT_MATRIX.md](docs/SUPPORT_MATRIX.md) | Supported objects, operations, APIs, API versions, platforms | You ask "does it support X?" |
| [docs/RELEASE.md](docs/RELEASE.md) | Release checklist, signing, notarization, SBOM | You cut a release |
| [BUILD_PLAN.md](BUILD_PLAN.md) | Releases in order; MVP intents INT-001 onward; known issues | You pick the next piece of work |
| [docs/intents/](docs/intents/BACKLOG.md) | One folder per intent (intent, design, evidence); backlog of parked ideas | You start or review an intent |
| [docs/delivery/intent-ledger.md](docs/delivery/intent-ledger.md) | Each intent traced to SPEC IDs, commit and tag | You audit what shipped and why |
| [CHANGELOG.md](CHANGELOG.md) | Release notes per version | You upgrade or announce a release |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to propose and land a change | You want to contribute |
| [SECURITY.md](SECURITY.md) | How to report a vulnerability privately | You found a security problem |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Community standards | Before you take part |

## Safety in one paragraph

DataLoader++ never asks for your Salesforce password (there is no username-password sign-in). Tokens live in your OS keyring or only in memory. Every write runs from a frozen, hashed plan that a person approved, against an org whose ID and user were verified at submit. Logs never hold record values or secrets. Use synthetic data for demos and bug reports; never attach client data to an issue.

## License

Apache License 2.0 for this source code. Third-party components, including PySide6/Qt, carry their own licenses (see `NOTICE` and [SPEC §17](docs/SPEC.md#17-packaging-and-open-source-governance)). DataLoader++ is an independent project, not affiliated with or endorsed by Salesforce.
