# DataLoader++

> Explore. Prepare. Protect. Validate. Migrate.

DataLoader++ is a local-first, open-source desktop app and command-line tool for getting data into Salesforce safely. You import CSV, Excel or Parquet files, profile and clean them, map them to Salesforce fields, check them against the target org, and load them through a plan you approve. Every connection is verified against the org you meant, production is read-only by default, and nothing is written without an approval tied to the exact plan.

**Status:** pre-release. The loader-first MVP (0.1.0 to 0.4.0) is built and passes its checks on Linux, Windows and macOS; a live end-to-end load against a Developer Edition org and the packaged Windows and macOS builds are still to be run. Masking and the privacy studio follow in V1. Until then, DataLoader++ is a loader and data-prep tool, not an anonymization tool.

## Why DataLoader++

A traditional data loader moves a CSV file into one org. That works when the file is already clean, already shaped like the target object, and you are loading into one org you know well. Most real loads are not like that:

- **The data is not ready.** Source files arrive as Excel workbooks, Parquet extracts or CSVs in the wrong encoding, with stray spaces, mixed date formats, duplicate rows and values that don't match the target picklists. Teams fix this in spreadsheets or scripts that nobody can rerun the same way twice.
- **The org is not the one you think.** Consultants and admins juggle many clients and many sandboxes. Loading into the wrong org, or into production by mistake, is the most expensive error there is.
- **Failures show up too late.** Without checks against the target org's own schema, you learn about a missing required field or a bad lookup from an error file after the rows were sent.
- **Nobody can say exactly what was sent.** When a load goes wrong, teams need to know which file, which mapping and which settings were used, who approved it, and which rows succeeded, so they can fix and retry only what failed.

DataLoader++ handles the whole path in one place: prepare the data, verify the org, validate against its schema, approve a frozen plan, send, then reconcile and retry. Each step is recorded so it can be repeated.

A traditional loader is still enough for a quick, one-off load of a clean CSV into an org you know well. DataLoader++ is for everything around it.

## What the MVP does

Everything below is built and covered by automated tests. Items not yet built are listed under [Roadmap](#roadmap).

**Clients, environments and sign-in**

- Environment Manager: a registry of clients, their org families and each environment (production, sandboxes), with workspaces kept separate per client.
- Sign in through the Salesforce CLI (`sf`) or an External Client App with OAuth PKCE. There is no username-password sign-in.
- Tokens are kept in the OS keyring. Connect, verify, switch and rebind all confirm the org ID and user before anything happens.
- Production is read-only by default.

**Import**

- CSV with delimiter guessing, in UTF-8 (default), UTF-16, cp1252 (Excel's Windows CSV) or Latin-1.
- Excel workbooks (.xlsx), one sheet at a time.
- Parquet files.

**Explore and prepare**

- Column profiling: null, blank, distinct and duplicate counts, lengths, number and date summaries, top values and flags.
- Data Explorer: a fast scrolling grid for large tables.
- Prepare screen with a live preview of each step. Transforms include trim, collapse whitespace, change case, replace and regex replace, split, concatenate, rename, reorder and exclude columns, derive a copy, cast types, blank to null, fill nulls, filter rows, parse dates and date-times, convert time zones, parse decimals, map values, and exact de-duplication with survivor rules.
- Recipes record your preparation steps so the same file can be prepared again, by anyone, the same way. Recipes can be exported and imported, and run as a stream with a memory guard (5 million rows by 50 columns in about 17 seconds on the build machine).
- Compare two tables row by row, and export to CSV or Parquet with a manifest.

**Org metadata and queries**

- Schema cache of the target org's objects and fields, stored locally per environment.
- SOQL workbench, with Bulk API 2.0 query for large results. Keep a result as a table and export it.

**Mapping**

- Map source columns to Salesforce fields with drag and drop, and keep saved versions of each mapping.
- Import existing Data Loader `.sdl` mapping files and Excel mapping sheets.
- Translation tables (cross-reference) to carry record IDs from one org to another.

**Validation**

- Checks against the target org before anything is sent: required fields, data types, picklist values by record type, dates, and lookups against records in the target.

**Plans, approval and sending**

- Every load is a frozen, hashed plan. A person approves it by typing a confirmation, and the approval is tied to that exact plan, mapping version and payload.
- Insert, update and upsert.
- Automatic API choice: REST Collections for small loads (under 2,000 records), Bulk API 2.0 above that.
- API budget check against the org's limits before sending.
- Final pre-send checks confirm the org, user and payload still match what was approved.
- Quick Load: a guided flow from file to approved plan for simple loads.

**Jobs, results and retry**

- A job journal that survives a crash or a closed window. Recovery never sends a row twice.
- Cancel a running job.
- Reconcile results to source rows by key, group errors by cause, and build a retry table of only the failed or unsent rows (for both REST and Bulk jobs). A retry goes through a new plan and a new approval.
- Reveal values for a failed row locally when you need them; logs never hold record values.

**Load Advisor**

- Rule-based advice for a load scenario: object order, parent links, which API to use and settings to check. Available as the Advisor page and `dlpp advise`.

**Command line**

- The `dlpp` CLI covers the same work for scripted and repeatable loads: `import`, `sheets`, `profile`, `validate`, `diff`, `export`, `advise`, `run`, `login`, `verify`, `client`, `env`, `workspace`, `recipe`, `mapping`, `plan`, `job`, `schema`, `xref` and `budget`. Every command can print JSON with `--json`.

**Desktop app**

- Four skins: Standard, Dark, High contrast and Glass.
- Settings page, Lucide icons and the Inter font.
- Local-first: your files and prepared data stay on your machine. No telemetry or analytics.

## How it compares with a traditional data loader

The "Salesforce Data Loader" column states only what Salesforce's own [Data Loader documentation](https://developer.salesforce.com/docs/platform/data-loader-impl/guide/data-loader-intro.html) says. "Not in its docs" means the documentation does not list the feature, not that it can't be done some other way. Rows marked *Roadmap* are not built in DataLoader++ yet.

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Import file formats | CSV, or a database connection | CSV (with delimiter guessing and several encodings), Excel (.xlsx), Parquet |
| Export file formats | CSV | CSV or Parquet, with a manifest |
| Data preparation (clean, transform, de-duplicate) | Not in its docs | Built in, with live preview |
| Repeatable preparation steps | Not in its docs | Recipes, exportable and run as a stream |
| Profiling and table diff | Not in its docs | Built in |
| Field mapping | Drag and drop; mapping files for the command line | Drag and drop, saved versions, `.sdl` and Excel mapping import |
| Carry record IDs between orgs | Not in its docs | Translation tables |
| Validation against the target org before sending | Not in its docs | Required fields, types, picklists by record type, dates, lookups |
| Several clients and environments kept apart | Not in its docs | Environment Manager with client-scoped workspaces |
| Org and user confirmed before a write | Not in its docs | Verified at connect and again at submit |
| Production protection | Not in its docs | Read-only by default |
| Approval tied to the exact load | Not in its docs | Frozen, hashed plan with typed approval |
| API used | SOAP API by default; Bulk API or Bulk API 2.0 when turned on in its settings (Bulk API 2.0 up to 150 million records) | REST Collections under 2,000 records, Bulk API 2.0 above, chosen automatically |
| API budget check before sending | Not in its docs | Checked against the org's limits |
| Crash-safe job journal | Not in its docs | Recovery that never resends |
| Results and retry | Success and error log files in CSV | Reconcile by key, errors grouped by cause, retry table of failed rows |
| Load advice | Not in its docs | Rule-based Load Advisor |
| Operations | Insert, update, upsert, delete, hard delete (with Bulk API), export and export all | Insert, update, upsert; query and export org records with SOQL. Delete: *Roadmap* |
| Desktop platforms | macOS and Windows | Windows 11 x64 and macOS on Apple Silicon (run from source today; installers *Roadmap*) |
| Command line | Batch operations, Windows only | `dlpp` CLI on Windows, macOS and Linux, with JSON output |
| Masking and anonymization | Not in its docs | *Roadmap* (privacy studio, 0.5.0) |

## Roadmap

Planned and not built yet:

- **Privacy studio (0.5.0):** masking and anonymization of prepared data.
- **SQL console (0.6.0).**
- **Signed installers** for Windows and macOS, and a **Check for updates** button.
- **Delete operations.**
- **Bulk errors and retry from the CLI** (the desktop app already does this).
- **Reopen and keep watching a Bulk job** after the app was closed.
- **Advisor Impact card:** a read-only list of the rules, flows, triggers and duplicate rules a load would touch.
- **Read-only source connectors:** SharePoint first, then Google, then SFTP.
- **Full encryption at rest** before 1.0. Until then, the data folder is owner-only and the app warns when the disk itself is not encrypted.

## Who it's for

- **Salesforce administrators** who load and fix data with Data Loader or spreadsheets and want fewer failed rows.
- **Consultants** who work across many client orgs and need each client's environments, credentials and files kept apart.
- **Data migration teams** who need preparation they can rerun and a record of exactly what was sent.
- **QA and release teams** who need repeatable, scripted loads in sandboxes from the `dlpp` CLI.

## Quickstart

DataLoader++ runs from source today. Packaged installers come later (see [Roadmap](#roadmap)).

```bash
uv sync --frozen
uv run dataloaderpp-gui      # desktop app
uv run dlpp --help           # command line
```

Requirements: Python 3.14, uv, Windows 11 x64 or macOS on Apple Silicon (the CLI also runs on Linux). Connected features need a Salesforce org you are allowed to use and either the Salesforce CLI (`sf`) signed in to it or an External Client App installed by its admin.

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

Apache License 2.0 for this source code. Third-party components, including PySide6/Qt, carry their own licenses (see `NOTICE` and [SPEC §17](docs/SPEC.md#17-packaging-and-open-source-governance)). DataLoader++ is an independent project, not affiliated with or endorsed by Salesforce. Salesforce and Data Loader are trademarks of Salesforce, Inc.
