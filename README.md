# DataLoader++

[![Gate](https://github.com/venkatviswa/dataloaderpp/actions/workflows/gate.yml/badge.svg?branch=build/0.6.0)](https://github.com/venkatviswa/dataloaderpp/actions/workflows/gate.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)](https://www.python.org/downloads/)

An open-source Salesforce data migration workbench.

**Explore. Prepare. Validate. Load. Reconcile.**

DataLoader++ is a local-first desktop app and command-line tool. You import CSV, Excel or Parquet files, profile and clean them, map them to Salesforce fields, check them against the target org, and load them through a plan you approve.

![An imported table in the data grid, with its column profile](docs/assets/screenshots/import-and-profile.png)

Data preparation runs locally, and your files, tables and results stay in a data folder on your machine. DataLoader++ talks to Salesforce only for connected work (sign-in, reading the org's metadata, queries and checks) and sends records only when you approve a load. No separate DataLoader++ cloud service is involved, and there is no telemetry.

**Status: pre-release.** Version 0.6.0 will be the first tagged release. It holds the loader-first MVP, the drop-off chart, an MCP server, made-up test data and the privacy studio with masking. Its automated checks pass on Linux, Windows and macOS, and the first live load has worked: the app inserted 100 made-up Accounts into a Developer Edition org. Still to come before the tag: a hand test of the whole app from the unsigned preview builds (see [Install a preview build](#install-a-preview-build)) and the full live end-to-end run. Development happens on the `build/0.6.0` branch.

| Capability | Availability |
|---|---|
| Insert, update, upsert | ✅ The Load step and Quick Load in the app, `dlpp run` on the command line |
| SOQL query and export | ✅ Query screen in the app, `dlpp query` on the command line, Bulk API 2.0 for large results |
| Files in: CSV, Excel `.xlsx`, Parquet | ✅ Export to CSV or Parquet |
| REST Collections and Bulk API 2.0 | ✅ Chosen automatically: Collections up to 2,000 records, Bulk API 2.0 above |
| Delete | Planned for 0.7.0 |
| Hard delete | Not planned for the first public release |
| Masking and anonymization | ✅ The Mask step in the app, `dlpp privacy` on the command line |
| Load with another tool | ✅ Download load-ready CSV after Validate, `dlpp export --load-ready` |

Writes are tested against a stand-in for Salesforce, and one live insert of 100 made-up Accounts into a Developer Edition org has worked. The full live end-to-end run is still to come.

## Why

Most real loads are not a clean CSV going into one org you know well:

- **The data isn't ready.** Files arrive as workbooks, Parquet extracts or CSVs in the wrong encoding, with stray spaces, mixed date formats, duplicates and values that don't match the target picklists.
- **The org isn't the one you think.** Consultants and admins work across many clients and sandboxes. Loading into the wrong org is the most expensive mistake there is.
- **Failures show up too late.** Without checks against the target schema, a missing required field or a bad lookup shows up in an error file after the rows were sent.
- **Nobody can say exactly what was sent.** After a bad load you need the file, mapping, settings and approval that were used, and which rows succeeded, so you retry only what failed.

DataLoader++ keeps the whole path in one place and records each step so it can be repeated. A traditional loader is still enough for a quick load of a clean file into an org you know well.

## Quickstart

To run DataLoader++ from source you need Python 3.14 and [uv](https://docs.astral.sh/uv/). The desktop app runs on Windows 11 x64 and macOS on Apple Silicon; the `dlpp` command line also runs on Linux.

```bash
git clone https://github.com/venkatviswa/dataloaderpp.git
cd dataloaderpp
git checkout build/0.6.0
uv sync --frozen --extra gui     # leave out --extra gui for the command line only
uv run dataloaderpp-gui          # the desktop app
uv run dlpp                      # the command line: a welcome and the first commands
```

Connected features need a Salesforce org you are allowed to use, and either the Salesforce CLI (`sf`) signed in to it or an External Client App that its admin set up.

## Install a preview build

Unsigned preview builds of 0.6.0 are made by the [Preview build](https://github.com/venkatviswa/dataloaderpp/actions/workflows/preview-build.yml) workflow on each push to `build/0.6.0`. Open the newest run, sign in to GitHub, and download from Artifacts:

- **Windows 11 x64:** `dataloaderpp-preview-windows-latest`, holding `DataLoaderPP-0.6.0-preview-unsigned-windows-x64.zip` and `SHA256SUMS-windows-x64.txt`.
- **macOS 14 or later on Apple Silicon:** `dataloaderpp-preview-macos-latest`, holding `DataLoaderPP-0.6.0-preview-unsigned-macos-arm64.dmg` and `SHA256SUMS-macos-arm64.txt`.

GitHub keeps each run's files for 30 days. Each download also holds the third-party notices, a software bill of materials and the build's smoke report. Check the file against its checksum line first: `certutil -hashfile FILE SHA256` on Windows, `shasum -a 256 FILE` on the Mac.

The builds aren't signed yet, so the first open needs one extra step:

- **Windows:** unzip anywhere and start `DataLoaderPP\DataLoaderPP.exe`. SmartScreen shows "Windows protected your PC": choose More info, then Run anyway. The command line is `DataLoaderPP\dlpp.exe`.
- **Mac:** open the disk image and drag `DataLoaderPP.app` to Applications, then open it. macOS says it can't check the app for malware: choose Done, open System Settings › Privacy & Security, and choose Open Anyway. The command line is `/Applications/DataLoaderPP.app/Contents/MacOS/dlpp`.

## Try it in five minutes, offline

The `examples/` folder holds a small, made-up accounts file with the usual problems: untidy state names, mixed date formats, two invalid dates, repeated rows and stray spaces. No org is needed.

```bash
uv run dlpp workspace create demo --unassigned
uv run dlpp import examples/accounts.csv --workspace demo --unassigned
uv run dlpp recipe run examples/tidy-accounts.recipe.json TABLE_ID --workspace demo --unassigned
```

Replace `TABLE_ID` with the `art_...` table ID that the import command prints.

The recipe reports 42 rows in, 37 out: two repeated rows are dropped and three rows whose dates can't be read are set aside, not lost. The full walk-through, including profiling, export and the Load Advisor, is in [Getting started](docs/GETTING_STARTED.md).

## What it does today

- **Clients and environments:** a registry of clients, their orgs and sandboxes, with each client's workspaces kept apart. Loads to production need you to tick "I understand this is a production load" as well as typing the short code; any environment can be set read-only.
- **Sign-in:** through the Salesforce CLI or browser sign-in (OAuth PKCE) with an External Client App. There is no username and password sign-in. The org ID and user are confirmed at every connect.
- **Import:** CSV with delimiter guessing (UTF-8, UTF-16, cp1252, Latin-1), Excel `.xlsx` one sheet at a time, and Parquet.
- **Explore and prepare:** column profiling, a fast grid for large tables, and a Prepare screen with a filter builder and a live preview of each step. Recipes record the steps so the same file can be prepared again the same way, and run as a stream with a memory guard.
- **Org metadata and queries:** a local cache of the target org's objects and fields, and a SOQL workbench with Bulk API 2.0 for large results (in the app).
- **Mapping:** drag and drop, saved versions, and import of Data Loader `.sdl` files and Excel mapping sheets. Lookups can find their parent by an External ID of the parent object, polymorphic lookups such as WhoId included, and owners can be matched by email, username or Federation ID. A saved mapping can be exported as a mapping file or an `.sdl` file, or opened in another workspace of the same client. Translation tables carry record IDs from one org to another.
- **Validation:** required fields, data types, picklist values by record type, state and country picklists, dates, email addresses and lookups, checked against the target org before anything is sent.
- **Plans and loading:** insert, update and upsert through a frozen plan that a person approves. Loads of up to and including 2,000 records use REST Collections; larger loads use Bulk API 2.0, and a table over one Bulk job's limits goes as several jobs under the same approval.
- **Jobs and retry:** a job journal that survives a crash, results matched back to source rows, errors grouped by cause, a retry table of the rows certainly not in Salesforce, and the successes (with their new record IDs) or failures saved as a CSV or Excel file. For Bulk jobs, the Jobs page and `dlpp job show` also show what Salesforce reported about each part, such as retries and processing time.
- **Where rows went:** every input row accounted for, stage by stage, as a waterfall or as ranked reasons, with an action for each group of rows that left (`dlpp trace` on the command line).
- **Lost Bulk jobs:** a Bulk job the app closed on is marked not sent if it never uploaded a row, so Retry can send it after a new approval, and Keep watching follows one still at Salesforce to its end (`dlpp job resume`).
- **Masking:** the Mask step finds personal data by column name and by value, masks it into a new table with made-up values that stay the same for the same person across objects, and checks the result in a privacy gate that a named reviewer approves. Strict privacy, for a client or one workspace, sends only an approved masked table, only to a sandbox or scratch org, and encrypts the workspace's stored files. See [Security and privacy](docs/SECURITY_AND_PRIVACY.md).
- **Load with another tool:** Download load-ready CSV on Validate saves the CSV our own load would send, ready rows only, with a manifest of the rows left out and the Data Loader settings to use.
- **Made-up test data:** Make up rows on the Import page, or `dlpp fake`, makes rows for one object from its saved Salesforce fields. Nothing is sent or loaded.
- **Load Advisor:** rule-based advice on object order, parent links, which API to use and what wasn't checked. Review in Advisor groups a finished job's failures by error code and field, with a suggested fix for each group; it is optional, and warnings from past failures stay off unless you turn them on.
- **Command line:** `dlpp` covers most of the same work for scripted loads, with `--json` on every command, and `dlpp mcp serve` lets a coding agent read, check, trace and draft plans while a person keeps the load approval. See the [CLI guide](docs/CLI_GUIDE.md).

The full list, with what is in the app, the CLI or both, is in [Features](docs/FEATURES.md).

## Screenshots

The rail on the left runs Home, then the seven steps (Import, Profile, Prepare, Mask, Map, Validate, Load), then Quick Load, Query and Advisor. Mask is optional unless strict privacy is on. The picture at the top is Import and Profile: the table and what each column holds. All data shown is made up.

| | | |
|---|---|---|
| ![Home with a workspace's seven steps](docs/assets/screenshots/home.png) | ![Prepare with a recipe of steps and a before and after preview](docs/assets/screenshots/prepare.png) | ![Map linking columns to Salesforce fields](docs/assets/screenshots/map.png) |
| Home: pick up a workspace where you left it. | Prepare: recorded, replayable cleaning steps. | Map: link columns to fields, with checks. |
| ![Validate with the checks' results and the rows they found](docs/assets/screenshots/validate.png) | ![Load with Plan this load checked and the approval code typed](docs/assets/screenshots/load.png) | ![Quick Load at its approve and run step](docs/assets/screenshots/quick-load.png) |
| Validate: local checks before anything is sent. | Load: plan the validated table, type the code, then Run. | Quick Load: one simple file, start to finish. |
| ![Mask with the sensitive fields found and how each is masked](docs/assets/screenshots/mask.png) | ![Where rows went as a waterfall of the rows lost at each stage](docs/assets/screenshots/where-rows-went.png) | ![The SOQL workbench with a read-only query and its results](docs/assets/screenshots/query.png) |
| Mask: find personal data and swap it for made-up values. | Where rows went: every row accounted for, stage by stage. | Query: read-only SOQL, keep a result as a workspace table. |
| ![Load Advisor with the load order, API plan and risks](docs/assets/screenshots/advisor.png) | | |
| Advisor: load order, API and risks; nothing is written. | | |

More pictures, and how they're made, are in [docs/assets/screenshots](docs/assets/screenshots/README.md).

## How it compares

Against Salesforce's own Data Loader, as its [documentation](https://developer.salesforce.com/docs/platform/data-loader-impl/guide/data-loader-intro.html) describes it. A dash means that documentation doesn't list the feature.

| | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Files in | CSV, or a database connection | CSV, Excel `.xlsx`, Parquet |
| Clean and transform | – | Built in, with a live preview and rerunnable recipes |
| Profiling | – | Built in |
| Check against the org before sending | – | Required fields, types, picklists, dates, emails, lookups |
| Many clients and orgs kept apart | – | Client-scoped workspaces, org confirmed at connect |
| Approval of the exact load | – | Frozen plan, approved by typing its short code |
| API | SOAP by default; Bulk API or Bulk API 2.0 when turned on | REST Collections up to 2,000 records, Bulk API 2.0 above, chosen automatically |
| Results and retry | Success and error CSV files | Matched to source rows, grouped by cause, retry table |
| Operations | Insert, update, upsert, delete, hard delete, export | Insert, update, upsert, SOQL query and export; delete not yet |
| Masking | – | Built in, with a privacy gate before anything is sent |
| Command line | Windows only | Windows, macOS and Linux, with JSON output |

The full matrix, with sources, is in [Comparison](docs/COMPARISON.md).

## Safety

- DataLoader++ never asks for your Salesforce password.
- With browser sign-in, the refresh token is kept in the OS keyring (never in a file) and the access token only in memory. With the Salesforce CLI, `sf` keeps its own sign-in and DataLoader++ holds the access token it is given in memory only.
- A load runs only from a frozen plan that a person approved. Right before the first request, the plan, the approval, the org, the user and the file's checksum are checked again; then the exact requests are built and bound to the job.
- Interrupted jobs keep their history in a job journal, and nothing is resent automatically. A job is marked as submitted before its first request. When the app can't tell whether a request reached Salesforce, the job is marked Unknown and must be reconciled; rows whose outcome stays unknown are never put in a retry table.
- Cancel works for running Bulk API 2.0 jobs. REST Collections jobs are short and have no cancel.
- Logs never hold record values or secrets. No telemetry.

More in [Security and privacy](docs/SECURITY_AND_PRIVACY.md). Use made-up data for demos and bug reports, and never attach client data to an issue.

## Current limitations

- No signed installers yet. The unsigned preview builds (a Windows zip and a Mac disk image, each with SHA-256 checksums) come from the repository's Preview build workflow, and Windows SmartScreen and macOS Gatekeeper warn before they open. Otherwise DataLoader++ runs from source.
- Masking is optional unless strict privacy is on: outside a strict workspace, exports and loads hold whatever the table holds. The privacy scan has no category for health or diagnosis columns yet.
- No delete or hard delete.
- In the app, Quick Load sends one simple file, and Validate's Continue to Load opens Plan this load for a mapped and validated table: check, type the code, then Run. Nothing is sent before the typed approval.
- A Bulk load can stay Running in Job history if Salesforce stops answering partway through. The app sends none of its rows again and won't make a retry table from it, so nothing goes twice by itself. Read the job's counts in Setup › Bulk Data Load Jobs and load only the rows not saved; the [changelog](CHANGELOG.md) has the steps. After you reopen the workspace, Keep watching can follow such a job to its end.
- The SOQL workbench, Quick Load and the drag-and-drop mapper are in the app only; `dlpp query` runs SOQL from the command line.
- Normal workspaces are kept in owner-only folders but not encrypted by the app; the app warns when the disk itself isn't encrypted. Strict privacy workspaces are encrypted, and need BitLocker or FileVault, so they can't be used on Linux. Full encryption for every workspace comes before 1.0.
- The Mac preview build is for Apple Silicon only.
- The app's own text is English only. Data in any language is fine.
- Only one live load has run so far: an insert of 100 made-up Accounts into a Developer Edition org. Updates, upserts and Bulk API 2.0 loads are tested against a stand-in for Salesforce until the full live run.

## Roadmap

After 0.6.0 come delete, a read-only SQL console and more Load Advisor checks (0.7.0); sandbox seeding (0.8.0); more Salesforce APIs (0.9.0); and signed installers with the public V1 (1.0.0). Read-only source connectors are planned too. Details in [Roadmap](docs/ROADMAP.md).

## Documentation

**Using DataLoader++:** [Getting started](docs/GETTING_STARTED.md) · [Features](docs/FEATURES.md) · [CLI guide](docs/CLI_GUIDE.md) · [Comparison](docs/COMPARISON.md) · [Security and privacy](docs/SECURITY_AND_PRIVACY.md) · [Benchmarks](docs/BENCHMARKS.md) · [Roadmap](docs/ROADMAP.md) · [Supported objects and platforms](docs/SUPPORT_MATRIX.md)

**Contributing:** [CONTRIBUTING](CONTRIBUTING.md) · [Specification](docs/SPEC.md) · [Architecture](docs/ARCHITECTURE.md) (stack in [section 6](docs/ARCHITECTURE.md#6-tech-stack)) · [Test plan](docs/TEST_PLAN.md) · [Threat model](docs/THREAT_MODEL.md) · [Decisions](docs/adr/README.md) · [Build plan](BUILD_PLAN.md) · [Intents](docs/intents/BACKLOG.md) · [Changelog](CHANGELOG.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Reporting a vulnerability](SECURITY.md)

Coding agents start from [CLAUDE.md](CLAUDE.md) and [AGENTS.md](AGENTS.md).

## License

Apache License 2.0. Third-party components, including PySide6 and Qt, carry their own licenses ([SPEC section 17](docs/SPEC.md#17-packaging-and-open-source-governance)). DataLoader++ is an independent project, not affiliated with or endorsed by Salesforce. Salesforce and Data Loader are trademarks of Salesforce, Inc.
