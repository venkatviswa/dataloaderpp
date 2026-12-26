# DataLoader++ — Product and Technical Specification

> **Explore. Prepare. Protect. Validate. Migrate.**  
> A local-first, open-source data engineering and privacy workbench for Salesforce.

| Document control | Value |
|---|---|
| Version | 0.6 — read-only local SQL console (V1) and Open in notebook export (V2) instead of a bundled Jupyter; storage split made explicit (TOML preferences, SQLite registry and workspace state, DuckDB per workspace, OS keyring); round 2: stricter test-first gate, CLI setup commands and console executable, GUI test layer |
| Date | December 12, 2026 |
| Status | Draft for architecture and implementation review; DEC-01 decided, other decisions in §19.1 still open |
| Decision owner | Venkat (default owner for every open decision unless reassigned) |
| Application name | DataLoader++ (working name; trademark review pending) |
| Distribution | Windows EXE installer; macOS DMG |
| Application license | Apache License 2.0; third-party licenses apply separately |
| Primary implementation | Python, PySide6, Polars, DuckDB |
| Intended audience | Product owner, architects, contributors, QA, security reviewers |

## Contents

0. [Change log](#0-change-log)
1. [Product vision](#1-product-vision)
2. [Scope and release boundaries](#2-scope-and-release-boundaries)
3. [User experience](#3-user-experience)
4. [Architecture](#4-architecture)
5. [Workspace and data contracts](#5-workspace-and-data-contracts)
6. [Data explorer and profiling](#6-data-explorer-and-profiling)
7. [Data preparation and recipes](#7-data-preparation-and-recipes)
8. [Privacy Studio](#8-privacy-studio)
9. [Salesforce connectivity and schema intelligence](#9-salesforce-connectivity-and-schema-intelligence)
10. [Mapping and preflight](#10-mapping-and-preflight)
11. [Data loading and reconciliation](#11-data-loading-and-reconciliation)
12. [Multi-object sandbox data preparation](#12-multi-object-sandbox-data-preparation)
13. [Security, privacy and compliance](#13-security-privacy-and-compliance)
14. [Non-functional requirements](#14-non-functional-requirements)
15. [Implementation structure and stack](#15-implementation-structure-and-stack)
16. [Testing and acceptance](#16-testing-and-acceptance)
17. [Packaging and open-source governance](#17-packaging-and-open-source-governance)
18. [Delivery roadmap](#18-delivery-roadmap)
19. [Risks and architecture decisions](#19-risks-and-architecture-decisions)
20. [References and glossary](#20-references-and-glossary)

## 0. Change log

### After v0.6: health conditions in the privacy scan (December 26, 2026)

Venkat, Dec 26: "Yes, add to 0.6.0", in answer to adding a health category to the scan. INT-152 adds "health condition or diagnosis" to the §8.1 supported categories: columns named for a diagnosis, ICD code, medical or chronic condition, disease, illness, comorbidity or allergy, and ICD-10 code shapes in their values. A bare "condition" is not enough, so product states and terms and conditions are left alone. Masking stays optional in normal workspaces. Lines changed: §8.1 supported categories.

### After v0.6: production loads (December 26, 2026)

Venkat, Dec 26: loading to production should not be blocked, only acknowledged. INT-148 replaces the production read-only default with an approval that needs "I understand this is a production load" as well as the short code, in the app and the CLI, recorded with the approval and checked again at the gate. Lines changed: REL-02, ENV-06, ENV-07, QL-03, STO-04, CON-04, §11 V1, LDS-06, AC-31 and the Environment Manager sketch. Read-only environments still refuse every load, and strict workspaces still never load to production ("Keep strict blocked", Dec 26).

### v0.6 round 2 (December 12, 2026)

Venkat said "Yes" to tightening STD-04 and closing three CLI gaps, and asked whether PySide6 GUI testing should be added too. The GUI test layer below is a recommendation in answer to that question, written in for his review. No safety rule was weakened: the CLI setup commands go through the same registry, verification and binding services as the UI, and the GUI tests add checks on top of the service tests rather than replacing any.

| # | Change | Where | New IDs |
|---|---|---|---|
| 1 | **STD-04 tightened** to match the starter docs: the failing run is saved as evidence and must fail for the expected reason (a test written after the code does not count); the intent closes only when the full suite passes and ruff, mypy and import-linter are clean on both OSs; a release is tagged only when every intent is green on the full gate | §15.2, AC-34 | — |
| 2 | **CLI setup commands**, so nobody needs the GUI even once: clients, environments and workspaces (create, list, show, archive), sign-in and verification (delegated `sf` CLI works headless; ECA PKCE opens the system browser); mappings, recipes and policies stay file-based | §15.1 | CLI-11–15; AC-39 |
| 3 | **CLI distribution**: installers ship a separate console `dlpp` executable on the PATH (Windows) or inside the .app with an opt-in link (macOS), because a windowed Windows EXE cannot write to a terminal; `uv tool install` from source; PySide6 moves to a `gui` extra so the CLI installs without it. PyInstaller specifics TBC | §15.1, §15, §17 | CLI-16; ADR-019 |
| 4 | **Headless proof in CI**: a job installs without PySide6, asserts it cannot be imported and runs the CLI suite, backing the import-linter rule | §15.1, §16.1 | CLI-17 |
| 5 | **GUI test layer (recommendation, answering Venkat's question)**: thin GUI over services; pytest-qt widget and flow tests on Windows, macOS and Linux CI (offscreen on Linux only, per Profile D); `QAbstractItemModelTester` on every custom model; the safety flows through real widgets; accessibility checks; a few screenshot comparisons in light and dark themes; a packaged smoke test of the EXE and DMG on a real display each release | §16.1.1 (new), §15, §18 | GUI-01–08; AC-40 |
| 6 | **MVP effect**: about 3 more intents (CLI setup commands, GUI test harness, packaged smoke and headless journey) and about 15–20 more hours; the rest folds into existing intents | §18.2 | — |

Round 2 adds no new decision.

**Decided December 12, 2026** (Venkat: "Yes. I will go with your suggestion"): DEC-16, the SQL console ships in V1 0.6.0, not the MVP; DEC-17, preferences use `preferences.toml`, a deliberate deviation from Profile D's `QSettings` (ADR-017 accepted). The MVP stays at about 49 intents.

**Starter doc edits round 2 implies** (listed, not made): `docs/TEST_PLAN.md` adds rows for `tests/gui` (GUI-02), model tests (GUI-03), accessibility (GUI-05), screenshots (GUI-06), packaged smoke (GUI-07), the headless CLI job (CLI-17) and AC-39 and AC-40, and its end-to-end row moves from "Blocked" to the GUI-04 flows; `BUILD_PLAN.md` adds three intents (CLI setup commands in 0.2.0, GUI test harness in 0.2.0, packaged smoke and headless CLI journey in 0.4.0) and done-when lines for INT-001 (headless CI job), INT-002 (two-executable bundle), INT-012 (harness hooks), INT-021 and INT-022 (`dlpp login`), INT-042 to INT-044 (GUI-04 flows) and INT-046 (both executables in preview builds); `docs/standards/ci.md` GUI job matrix and the no-PySide6 job; `docs/RELEASE.md` packaged smoke checklist and PATH step; `docs/SUPPORT_MATRIX.md` where `dlpp` lives per OS; `docs/ARCHITECTURE.md` stack table (`gui` extra, QtTest model tester, screenshot tool); new `docs/adr/0019`; `CLAUDE.md` rule 1 adds "full suite and gates green before the intent closes" if not already stated.

### v0.5 → v0.6 (December 12, 2026)

v0.6 adds the two items Venkat approved on December 12: local data query ("Add to v0.5 queue") and the storage split ("Sure let's spec it that way"), then "Write v0.6 now". The earlier queue items (Load Advisor, starter doc notes) were already in v0.5 (§11.8 and the starter set) and are unchanged. No safety rule was removed or weakened: the SQL console is read-only, locked down at the engine and never shows more than the Data Explorer; notebook export is an export under the existing export policy; the preferences file holds no client data. Facts added in this version cite [S33]–[S36]; anything not confirmed is marked **TBC**.

| # | Change | Where | New IDs |
|---|---|---|---|
| 1 | **No bundled Jupyter.** Reasons recorded: installer size and signing, bypass of masking, client isolation and audit by a general kernel, and local-server support burden | §6.1, §19 | ADR-018 |
| 2 | **Read-only SQL console (V1 0.6.0, DEC-16 decided).** Editor, results grid, saved queries; one read-only statement per run; DuckDB child process over a console snapshot with external access off, file system disabled, extensions off and configuration locked [S33]; console views only, never more than the Data Explorer shows; audit by literal-free fingerprint; results that leave are exports. Ships only if the enforcement spike passes. CLI parity via `dlpp sql` | §6.1.1, §6.1.2 (new), §3.2, §4.1, §9.2, §15, §15.1, §16.2, §18 | SQL-01–11; CLI-10; AC-37; DEC-16 |
| 3 | **Open in notebook (V2) and launching a user's own tool (later).** Writes a notebook (`.ipynb` or marimo `.py`) plus a read-only DuckDB snapshot; treated as an export; nothing bundled or installed | §6.1.3 (new), §18.1 | NBK-01–05 |
| 4 | **Storage split made explicit.** `preferences.toml` (global UI preferences only, platform config folder), app-level `registry.sqlite` (registry, workspace index, client-scoped recents), per-workspace `state.sqlite` (metadata, journal, audit), one `data.duckdb` per workspace, OS keyring for secrets. Clarifies v0.5, which made the registry global (§5.1) but showed only a per-workspace `state.sqlite` (§5.3) | §4.1, §5.1, §5.1.1, §5.3, §5.4 (new), ENV-05, §13, §13.1, §15 | STO-01–10; AC-38 |
| 5 | **Recents decision.** Recent workspaces and files stay client-scoped in `registry.sqlite`, never in the TOML file, because file and folder names often contain client names; Clear recents and Remember recents settings; default workspace folders named by UUID | §5.4 (STO-08, STO-09), §3.2 | — |
| 6 | **Preferences in TOML, state in SQLite, data in DuckDB**, recorded as a deliberate deviation from Profile D's `QSettings` recommendation (CLI shares defaults without importing PySide6; readable and testable without Qt) | §5.4, §19 | ADR-017; DEC-17 |
| 7 | **Threats added** for the console, notebook export, preferences and recents | §13.2 (new) | — |
| 8 | **MVP unchanged at 46 intents.** The storage split folds into INT-006, INT-007 and INT-012; the console adds about 4 intents to V1 0.6.0 (DEC-16) | §18.2 | — |
| — | Small fixes: §13.1 option D and ENC-06 now name both SQLite stores; §2 gains local query and storage rows; references [S33]–[S36]; glossary terms; American spelling ("labeled") in REL-05 and CON-12 | §2, §13.1, §20 | — |

**Still open for Venkat:** DEC-04 (encryption at rest), DEC-06 (unattended CI writes, V1), DEC-14 (keep or strike B1–B5), DEC-15 (device flow and client credentials, V1).

**Starter doc edits this version implies** (listed, not made): `docs/ARCHITECTURE.md` §4 (say registry in app-level `registry.sqlite`, workspace `state.sqlite`, `data.duckdb`, `preferences.toml`) and its stack table (tomli-w, platformdirs, console engine); `BUILD_PLAN.md` done-when lines for INT-006 (`registry.sqlite`, STO-05), INT-007 (`state.sqlite`, `data.duckdb`, `tmp/`, UUID folders, STO-06, 07, 09) and INT-012 (`preferences.toml`, recents, STO-02–04, 08), and the V1 0.6.0 row (console, about 4 intents); `docs/THREAT_MODEL.md` new rows T-17 onward from §13.2; `docs/TEST_PLAN.md` new tests for AC-37 and AC-38 (preferences scan, console lock-down); new `docs/adr/0017` and `docs/adr/0018`; `CLAUDE.md` rule 7 to cover `registry.sqlite` and `preferences.toml`; `docs/SUPPORT_MATRIX.md` store locations per OS; a note in `docs/standards/profile-d-desktop.md` pointing to ADR-017; refresh `docs/SPEC.md` from this file.

### v0.4 → v0.5 (December 9, 2026)

v0.5 records Venkat's release-shape decision and the items he approved on December 9. No safety rule from v0.4 was removed or weakened: the Load Advisor only reads and recommends, every new sign-in method ends in the same verification, binding and keyring rules (CON-03, CON-04, CON-07), and production stays read-only by default. Facts added in this version cite [S30]–[S32]; anything not confirmed is marked **TBC**.

| # | Change | Where | New IDs |
|---|---|---|---|
| 1 | **DEC-01 decided: loader-first MVP first** ("Let's focus on MVP", Venkat, December 9, 2026). §2 gains an MVP column; §18 is reorganized as releases: MVP (0.1.0 to 0.4.0), then V1 (0.5.0 to 1.0.0), then V1.x and V2+. Requirement tables keep their milestone tags (M0–M7); §18.1 maps each milestone to its release. | §2, §18, §19.1 | REL-01–05 |
| 2 | **Load Advisor**: a rule-based adviser that turns the API router's recommendation, preflight checks and the API budget estimate into a plain answer for a load scenario ("200 accounts and 500 contacts: what should I do?"). Read-only, every line traced to a check, offline file-only mode. Rule-based in the MVP; an optional opt-in LLM follow-up layer in V2 that sees advisor findings and schema only, never rows, and never executes anything | §11.8 (new), §3.2, §3.4, §15.1 | ADV-01–11; AC-35; ADR-014 |
| 3 | **Sign-in methods**: MVP builds delegated Salesforce CLI login first (CON-08), then browser PKCE against an External Client App (CON-01). OAuth device flow for browserless machines (CON-11) and client credentials flow for server-to-server runs (CON-12) are added as "evaluate for V1". The username-password flow is explicitly not supported (CON-13): Salesforce blocks it by default in orgs created in Summer '23 or later [S31], and it would put the user's password in the app | §9.1.1, §5.1.1, §19 | CON-11, CON-12, CON-13; AC-36 |
| 4 | Effort and plan updated for the MVP: about 46 step-sized intents (INT-001 to INT-046), listed in the repository's BUILD_PLAN.md | §18.2 | — |
| — | Small fixes: §2's "first useful preview" column replaced by the MVP column; DEC-14 notes that B6 is answered by DEC-01; DEC-04, DEC-06 and DEC-14 (B1–B5) stay open | §2, §19.1 | — |

**Still open for Venkat:** DEC-04 (encryption at rest; the MVP needs an answer before its first result artifacts are written, see §18.2), DEC-06 (unattended CI writes, V1), DEC-14 (keep or strike B1–B5).

### v0.3 → v0.4 (December 9, 2026)

v0.4 folds in the v0.3 review. Nothing in v0.3's safety content was removed or weakened: every new path (CLI login reuse, JWT, Quick Load, headless CLI) goes through the same verified binding, frozen plan, privacy gate and production read-only default. Salesforce facts added in this version cite official documentation and vendor sources ([S14]–[S29]); anything not confirmed is marked **TBC** (to be confirmed) and tracked as a spike item.

**From the review (approved for v0.4)**

| # | Change | Where | New IDs |
|---|---|---|---|
| 1 | Sign-in fallback beside ECA: delegate to an existing Salesforce CLI (`sf`) login, and OAuth 2.0 JWT bearer for CI/headless; same verification, binding and keyring rules; connected-app usage restrictions surfaced, never worked around | §9.1, §5.1.1 ERD | CON-08, CON-09, CON-10; ADR-009; AC-25 |
| 2 | Cross-org reference translation: Owner (User), Queue, RecordType, Pricebook, PricebookEntry, Product and similar mapped by stable keys, never raw source IDs | §10.1 (new) | XREF-01–09; ADR-013; AC-26 |
| 3 | Data Loader parity load settings: assignment rule and duplicate rule headers, insert-nulls, date format and time zone, batch/partition size, Set Audit Fields (permission-gated), import of `.sdl` and Excel mapping sheets | §11.5 (new), §10 | LDS-01–10, VAL-09, VAL-10; AC-27, AC-28 |
| 4 | API budget preflight: estimate API calls, Bulk batches and query jobs against `/limits` before approval, re-check at submit | §11.6 (new) | BUD-01–06; AC-29 |
| 5 | Sandbox sampling strategy for the root population: explicit keys, filters, seeded random, stratified, relationship-closed subset, size caps | §12.3 (new) | SMP-01–09; AC-30 |
| 6 | Quick Load: a five-step guided path for admins beside the full workbench, on the same services and gates | §3.4 (new) | QL-01–07; AC-31 |
| 7 | Headless CLI from M1 (was V2+), sharing the application services; human approval bound to plan hash for writes | §15.1 (new), §4.1 diagram, §18 | CLI-01–09; ADR-010; AC-32 |
| 8 | Concrete encryption-at-rest options with a recommendation, marked as a decision | §13.1 (new), §13, §15 | ENC-01–06; ADR-011; DEC-04; AC-33 |
| 9 | Engineering standards: Python 3.14 minimum, uv, Venkat's Python 3.14 engineering standards (test-first, ruff, mypy, Pydantic); model provenance policy with no Chinese-origin models (no Qwen, BGE, GTE) for any optional NER or embedding model | §15.2 (new), §15 table | STD-01–08; ADR-012; AC-34 |
| — | Small fixes: ADR-007 now precedes ADR-008; CON IDs in order; open decisions converted to a table with an owner field (default Venkat) | §9.1, §19 | DEC-01–14 |

**Added beyond the review** (gaps found while editing; strike any you don't want)

| # | Change | Where | Why |
|---|---|---|---|
| B1 | Native relationship-by-external-ID serialization (Bulk CSV `Relationship__r.ExternalId__c`, polymorphic `ObjectType:Relationship.Field`) as an alternative to query-then-rewrite | XREF-07 | Saves lookup queries and API budget when the parent has an indexed unique key [S18] |
| B2 | Picklist value translation across orgs, including inactive and restricted values | XREF-08 | Values often differ between client orgs and sandboxes; a silent mismatch fails the load or stores the wrong value |
| B3 | Always send an explicit assignment-rule choice on REST writes | LDS-01 | REST applies active assignment rules by default when `Sforce-Auto-Assign` is omitted [S19]; an implicit default would surprise users |
| B4 | No silent truncation: over-length values block unless an explicit, reported truncation step is in the recipe | LDS-10 | Data Loader users expect a truncation option; making it explicit keeps lineage honest |
| B5 | Read-only load-window checklist (automation bypass switches the client owns, sharing recalculation, sandbox email deliverability, integration users) shown before large writes | §11.7 (new) | Most failed migrations are runtime side effects, not mapping errors; the tool still never disables automation itself |
| B6 | Loader-first MVP recorded as a roadmap option and a decision | §18, DEC-01 | Matches the review's estimate; lets the first usable release ship before the full privacy pillar |

**Effect on effort:** items 1–9 add roughly 15–20 build steps to the v0.3 plan (most land in M3–M5). The estimate in §18 is updated.

## 1. Product vision

### 1.1 Problem

Salesforce administrators and migration consultants often move between CSV files, spreadsheets, data-cleaning utilities, custom Python scripts, metadata tools and data loaders. Data quality problems are frequently discovered only after an API job fails. Teams that need representative sandbox data face an additional challenge: production identifiers and sensitive attributes cannot simply be copied into non-production environments.

DataLoader++ unifies dataset exploration, repeatable transformation, sensitive-data discovery, privacy-preserving preparation, Salesforce-aware validation, loading and reconciliation in one desktop workspace. The product must be useful even without Salesforce access.

### 1.2 Goals

- Provide a practical alternative to routine native Data Loader workflows without sacrificing predictable execution or visibility into failures.
- Prevent avoidable data quality and mapping errors before an API write.
- Enable controlled preparation of representative, privacy-protected sandbox data before it is uploaded.
- Preserve business relationships, unique keys and relevant test behavior where allowed by the selected privacy policy.
- Support reusable, inspectable, version-controlled recipes rather than one-off spreadsheet edits.
- Run local processing without a hosted application, mandatory account, external AI service or GPU.
- Organize multiple client Salesforce estates in a persistent three-level environment registry, with explicitly scoped connections, workspaces and execution plans.
- Ship self-contained installers for Windows and macOS; no separate Python or Java installation required.

### 1.3 Users and jobs to be done

| Persona | Primary job | Success outcome |
|---|---|---|
| Salesforce administrator | Prepare and load business records | Correct mapping, fewer errors, safe retry |
| Migration consultant | Repeat migrations across environments | Reusable recipes, reproducible results, reconciliation |
| QA / test-data engineer | Populate sandboxes with representative records | Privacy policy applied, relationships intact |
| Privacy / security reviewer | Review handling of sensitive fields | Explicit policy, redacted evidence, fail-closed release gate |
| Data engineer / analyst | Profile and clean a local dataset | Inspectable transformations, portable export |
| Enterprise platform owner | Control org access and operations | Approved OAuth, least privilege, production safeguards |

### 1.4 Operating modes

| Mode | Salesforce required? | Output |
|---|---|---|
| Standalone preparation | No | Cleaned CSV, Parquet, privacy report, recipe |
| Data Loader preparation | Optional for schema validation | Salesforce-compatible CSV and mapping artifact |
| Connected loading | Yes | Insert/update/upsert/delete/export results and reconciliation |
| Privacy-protected sandbox transfer | Yes for direct transfer; no for file-only masking | Masked dataset or controlled sandbox load |

Privacy-protected transfer is a stricter execution profile, not a separate fork of the application. In-place masking of refreshed sandboxes is a later capability because the data already exists in the destination.

### 1.5 Positioning and success measures

The strongest differentiation is **metadata-aware data quality + local-first privacy + safe loading**, rather than generic EDA or a new loader UI alone. Compare against Salesforce Data Loader, Salesforce Data Mask, Dataloader.io, Salesforce Inspector Reloaded, OpenRefine and Power Query through an explicit competitor review before public launch. The differentiation hypothesis is not yet market-validated.

Measure on a synthetic migration benchmark and pilot projects: time from import to validated payload, avoidable rejection rate, percentage of required masking rules completed, reconciliation completeness, repeated-run consistency, peak memory, and time to resolve common failures. No claim of HIPAA compliance, perfect PII discovery or universal superiority is permitted.

## 2. Scope and release boundaries

Priority terms: **P0** = required for the indicated release; **P1** = follow-up after that release's core is stable; **P2** = deferred. These are proposed sequencing decisions, not delivery commitments.

MVP is the first usable release (0.4.0, DEC-01): a loader for administrators and consultants that prevents avoidable errors before an API write. It is not a sandbox-masking tool; privacy-protected transfer stays blocked until the privacy studio ships in V1.

| Capability | MVP (0.4.0) | V1.0 target | Later |
|---|---|---|---|
| CSV/Excel import, grid, profiling | P0: CSV, XLSX, virtual grid, profiling (EXP-01–06) | Robust, Parquet support, outliers and comparison (EXP-07, 08) | More formats and connectors |
| Cleaning, filtering, exact duplicates, recipes | P0: PREP-01–06, PREP-09 | Joins (PREP-07), fuzzy review (PREP-08) | Visual DAG builder |
| Privacy discovery, structured masking, policies | Drop or null whole fields and exclude from payload only; no masking studio, no strict mode | P0: structured policies and strict sandbox gate (§8) | Advanced privacy metrics |
| Free-text handling | Drop/null whole field | Fail-closed exclusion or reviewed redaction | Optional local NER, document scanning |
| Encryption at rest | ENC-01 volume check (warn) and ENC-06; rest per DEC-04 (§13.1) | ENC-01–06 per DEC-04 | — |
| Multi-client Environment Manager | P0: registry, tree, verified bindings, isolation, safe switching (ENV-01–12) | Unchanged | Optional approved discovery and shared templates |
| Sign-in | Delegated `sf` CLI login (CON-08), then ECA PKCE (CON-01); CON-10, CON-13 | JWT bearer (CON-09); evaluate device flow (CON-11) and client credentials (CON-12) | — |
| Salesforce metadata, SOQL | P0: Describe, UI API, read-only SOQL workbench | Unchanged | Extended object-specific support |
| Local data query (SQL over workspace data) | No (DEC-16: V1) | Read-only SQL console (SQL-01–11, CLI-10) in 0.7.0 | Open in notebook export (NBK-01–04), V2; launch a user-installed tool (NBK-05) |
| Local storage and preferences | P0: store split, TOML preferences, client-scoped recents (STO-01–09) | Support bundle rule (STO-10) | — |
| Field mapping and preflight | P0: VAL-01–07, VAL-09, VAL-10 | VAL-08 inventory (P2) | More domain rules |
| Bulk operations and results | Insert, update, upsert via REST Collections and Bulk 2.0; Bulk 2.0 query export | Soft delete, REST Composite and Rows | Hard delete, additional compatibility adapters |
| Differentiated API support | REST Describe, UI API | Composite Graph pilot; Bulk 1.0 serial and GraphQL read if justified | SOAP, GraphQL writes, CDC, Metadata/Tooling extensions |
| Cross-object identity and references | Translation tables (XREF-01–05, 09) | Explicit parent-child migration with stable external keys; XREF-06–08 | Complex graph orchestration and cyclic repair |
| Load settings, API budget | LDS-01–05, 08, 10; BUD-01–05 | LDS-06, 07, 09; BUD-06; load-window checklist (§11.7) | Advanced settings import |
| Load Advisor | Rule-based adviser (ADV-01–09, 11) | Unchanged | Optional LLM follow-up layer, V2 (ADV-10) |
| Load traceability chart | Counts in Validate and Job history only | Drop-off chart by stage with the rows and reasons behind each bar (0.5.0) | — |
| Generated test data | No | Made-up rows for one object from cached metadata (0.5.0); parent and child with sandbox seeding (0.8.0) | Advanced synthetic data |
| Quick Load guided path | QL-01–05 | QL-06, QL-07 | Saved template sharing |
| Headless CLI | Offline, read, advise, plan and interactively approved run (CLI-01, 02, 04, 05, 07–09) | Privacy commands (CLI-03); unattended runs per DEC-06 (CLI-06); MCP server over stdio (0.5.0, a person keeps the load approval) | SDK |
| Sampling and multi-object seeding | No | SMP, §12.1 | In-place masking (V1.x) |
| Installers | Unsigned one-folder preview builds for Windows x64 and macOS Apple Silicon | Signed Windows installer, notarized DMG (§17) | Auto-update |
| In-place masking | Not supported | Not required | V1.x, separately reviewed |
| Optional AI, scheduler, CDC | No | No | V2+ |

| ID | Release rule |
|---|---|
| REL-01 | Releases ship in order: MVP (0.1.0 to 0.4.0), V1 (0.5.0 to 1.0.0), V1.x, V2+. A requirement's release is the column above; the milestone tag in its own table (M0–M7) names its capability gate (§18.1). |
| REL-02 | Every safety rule applies from the first release that has the capability: verified binding, frozen and hashed plan, approval record, the production acknowledgement at approval (INT-148, Dec 26, 2026, replacing the production read-only default), no secrets in logs. The MVP has no reduced-safety mode. |
| REL-03 | Until the privacy studio ships (V1), any workspace or client policy set to strict privacy mode refuses connected writes and says why; the MVP never offers an unmasked path for a privacy-protected transfer. |
| REL-04 | The MVP is described in README, release notes and UI as a loader and data-prep tool, never as a masking or anonymization tool. |
| REL-05 | MVP preview builds are labeled "preview, unsigned" until signing (§17) is in place; signing certificates are a cost Venkat approves. |

**Non-goals for V1:** full ETL platform, data warehouse, automatic discovery of all business relationships, unattended migration daemon, generic Salesforce backup/restore, unrestricted production masking, automated legal compliance certification, and a universal all-object sandbox clone. Do not include hard delete in the initial public release.

## 3. User experience

### 3.1 Primary workflow

```mermaid
flowchart TD
    A[Create or open workspace] --> B[Import file or query source org]
    B --> C[Profile and inspect data]
    C --> D[Build transformation recipe]
    D --> E{Privacy policy required?}
    E -- Yes --> F[Discover sensitive fields and approve policies]
    F --> G[Mask and scan resulting dataset]
    G --> H{Privacy gate passes?}
    H -- No --> F
    H -- Yes --> I[Map to target schema]
    E -- No --> I
    I --> J[Preflight validation]
    J --> K{Blocking issues?}
    K -- Yes --> D
    K -- No --> L{Export or load?}
    L -- Export --> M[Export prepared artifact]
    L -- Load --> N[Review frozen plan and destination]
    N --> O[Execute and monitor job]
    O --> P[Reconcile success, failure and unprocessed rows]
    P --> Q{Remediation needed?}
    Q -- Yes --> R[Create reviewed retry plan]
    R --> J
    Q -- No --> S[Close job and export evidence]
```

For standalone export without a target, mapping and Salesforce-specific validation are skipped; strict privacy validation remains mandatory for artifacts designated as privacy-protected. Transformations may be iterated before the final artifact is frozen.

### 3.2 Desktop shell

Use a workbench layout with contextual tabs rather than a single linear wizard. Retain a guided workflow for new users.

```mermaid
flowchart TB
    subgraph Shell[PySide6 desktop shell]
        Header[Workspace selector | Client / Org / Environment | Activity]
        EnvTree[Dockable Environment Manager]
        Nav[Navigation: Data, Profile, Query, Prepare, Privacy, Map, Validate, Jobs]
        Center[Main pane: virtual data grid, charts, editor, results]
        Inspector[Context pane: field details, issues, policy or applied steps]
        Status[Status: worker progress, API state, local storage]
        Header --> EnvTree
        EnvTree --> Center
        Header --> Nav
        Header --> Center
        Nav --> Center
        Center --> Inspector
        Center --> Status
    end
```

| Screen | Key interactions |
|---|---|
| Home / Workspaces | Open/create workspace; recent projects for the active client only (STO-08); quick offline import |
| Environment Manager | Collapsible client / org family / environment tree; search, CRUD, connect, verify, switch and pin source/target |
| Connections | OAuth, delegated CLI and JWT profiles attached to environment leaves; verified identity and separate source/destination roles |
| Data Explorer | Paginated/virtualized grid; filter, sort, search, explicit raw-view access |
| Profile | Column statistics; distributions; anomaly and duplicate drill-down |
| SQL Console (V1) | Read-only SQL over the workspace's console views; results grid, saved queries, cancel; export through the restricted path (§6.1) |
| Prepare | Applied steps, preview diffs, reorder/edit steps, undo/redo |
| Privacy Studio | Detection evidence, policy assignment, masked preview, coverage gate |
| Mapping | Source/target columns, metadata, suggestions, transformations, exclusions |
| Validation | Blocking errors, warnings, unverified rules, affected row filters |
| Load / Export | Immutable plan, operation details, destination, counts and approval |
| Quick Load | Five-step guided single-object load for admins on the same services and gates (§3.4) |
| Load Advisor | Describe a load (objects, counts, operation, target) and get load order, API choice, blocking checks and API cost, each traced to a check (§11.8) |
| Jobs / Errors | Status, progress, server job IDs, result groups, reviewed retry |
| Settings | Storage, proxy, limits, theme, credential policy, retention; Reset preferences, Clear recents, Remember recents (§5.4) |

Accessibility: keyboard navigation, accessible labels, color-independent issue severity, scalable fonts, dark/light/system themes. Never use color alone to indicate a production environment. Default previews in privacy mode mask sensitive values; revealing raw values is explicit, policy-controlled and not recorded as plaintext in logs.

### 3.3 Environment Manager (P0)

The Environment Manager is a persistent, dockable left-side connection explorer, independent of any individual migration workspace. It represents three levels, exactly: **Client → Org Family → Environment**. The UI calls the middle level **Org** for simplicity. An org family represents a logical Salesforce production landscape, not a Salesforce API object. Every actual production org and sandbox is a distinct Salesforce org with its own verified org ID. Names below are illustrative only, not assertions about a real client's infrastructure.

```mermaid
flowchart TD
    C[Cigna - client] --> P[Pharmacy Benefits - org family]
    C --> H[Health Insurance - org family]
    C --> M[Provider Management - org family]
    P --> PP[PROD]
    P --> PD[DEV]
    P --> PQ[QA]
    P --> PU[UAT]
    P --> PF[Full Copy]
    H --> HP[PROD]
    H --> HD[DEV]
    H --> HU[UAT]
    M --> MP[PROD]
    M --> MS[SIT]
    classDef prod fill:#fce8e6,stroke:#b91c1c,color:#7f1d1d
    class PP,HP,MP prod
```

Illustrative tree layout:

```text
ENVIRONMENT MANAGER                     +  Search  Collapse
  v Cigna
    v Pharmacy Benefits
      PROD       [Production]
      DEV        [Sandbox | Connected]
      QA         [Sandbox | Disconnected]
      SIT        [Sandbox | Disconnected]
      UAT        [Sandbox | Connected]
      Full Copy  [Sandbox | Refresh review required]
    > Health Insurance
    > Provider Management
    ... up to 20+ org families for the client
  > Client B
  > Personal / Learning

Active: Cigna / Pharmacy Benefits / DEV
Source: Cigna / Pharmacy Benefits / PROD
Target: Cigna / Pharmacy Benefits / DEV
```

| ID | Functional requirement |
|---|---|
| ENV-01 | Add, edit, archive and search clients; add/edit/archive org families and environments under the selected parent. Support at least 20 org families per client and multiple sandboxes per family without hard-coded names. |
| ENV-02 | Allow one production environment per org family (zero while setting up, or for standalone developer/scratch-only families), enforced by the registry. DEV, QA, SIT, UAT, staging and other aliases are user-defined and not proof of environment type. |
| ENV-03 | Use a PySide6 QDockWidget and QTreeView with a custom QAbstractItemModel, QSortFilterProxyModel with ancestor-aware filtering, context menus and accessible status icons/text. Support expand/collapse by node, expand/collapse all, hide/show entire dock, restore width and expanded nodes on restart. |
| ENV-04 | Context actions: add child, rename, edit, archive, connect, disconnect, test connection, refresh metadata, view org details, set source, set target, open query editor and open a scoped workspace. Environment-specific actions only on leaf nodes. |
| ENV-05 | Persist the registry, client-scoped recents and per-client UI state in `registry.sqlite`, and global non-secret display preferences in `preferences.toml` (§5.4). Use stable UUIDs, never names or tree paths as identifiers. Renaming a node must not break jobs, saved recipes or credential references. Export/import non-secret registry configuration only, requiring re-verification after import. |
| ENV-06 | Display connection state (not configured, disconnected, connecting, verified, expired, identity mismatch, unavailable), verified org type, last verification and explicit production and read-only indicators, in words (a Read-only chip on any read-only environment, INT-148). Do not connect to all orgs on startup or automatically authenticate on selection. |
| ENV-07 | A leaf may have multiple named credential profiles for different authorized identities; profiles appear in its details panel, not as a fourth tree level. Each operation pins an explicit profile. Every environment starts read-write (INT-148, Dec 26, 2026, Venkat: "I don't want to block it"); a production saved read-only by the earlier default stays read-only and offers Allow writes and Keep read-only. |
| ENV-08 | Selecting an environment updates browsing context only. Source and destination selectors are separate, display full client/org/environment breadcrumbs, and never silently retarget an existing job, mapping or workspace. Show both breadcrumbs and verified org IDs in write approval. |
| ENV-09 | Client is an isolation boundary: scope workspaces, artifact storage, masking keys, secrets, caches, queries, job history and recents to a client; prohibit cross-client direct transfers and ordinary cross-client moves in V1. Offline unassigned workspaces require explicit assignment before connected use. Configuration-only reuse between clients requires explicit export/import and sanitization. |
| ENV-10 | On archive, preserve historical IDs, plans and audit links; block new operations. Disconnect and revoke/delete local credential material only through explicit action. No silent cascading deletion of artifacts or active jobs. |
| ENV-11 | Support manual registration and verified connection in V1. Optional authorized sandbox inventory discovery may be evaluated later; discovered leaves require confirmation and independent credentials/identity verification. Never infer a sandbox relationship from its name. |
| ENV-12 | Sandbox refresh/recreation can invalidate org identity, credentials, metadata and target ID mappings. A changed org ID blocks existing plans and jobs from being retargeted. Require explicit rebind, new target binding version, metadata refresh, invalidation of stale lookup mappings and fresh approval. Preserve prior binding for history. Treat suspected refresh with unchanged identity as requiring review too. |

### 3.4 Quick Load (new in v0.4)

Quick Load is a short guided path for administrators who need a single-object import or update and do not want the full workbench. It is a different front door, not a different engine: every step calls the same application services, and every gate in the workbench applies unchanged.

```mermaid
flowchart LR
    Q1[1. Target: environment, object, operation] --> Q2[2. File: pick CSV or XLSX]
    Q2 --> Q3[3. Map: auto-suggest, review, save]
    Q3 --> Q4[4. Check: preflight and API budget]
    Q4 --> Q5[5. Approve and run: frozen plan, results]
    Q4 -- blocking issue --> Q3
    Q5 --> R[Results and retry file]
    Q3 -. open in workbench .-> W[Full workbench with same artifacts]
```

| ID | Requirement | Priority |
|---|---|---|
| QL-01 | Five steps: target (environment leaf, object, operation), file, mapping, checks, approve and run. Each step shows the full client / org / environment breadcrumb and verified org ID. | P0 (M4) |
| QL-02 | Operations: insert, update, upsert on one object. Delete, multi-object, Composite Graph and privacy-protected transfers are not offered in Quick Load; the user is sent to the workbench. | P0 |
| QL-03 | Uses the same import, mapping (VAL-01–10), cross-org translation (§10.1), load settings (§11.5), API budget preflight (§11.6), frozen execution plan, job journal and reconciliation as the workbench. No shortcut skips approval, verification, a read-only environment's refusal or the production acknowledgement (INT-148). | P0 |
| QL-04 | If the workspace or client policy is strict privacy mode, Quick Load refuses to run and explains why; it never offers an unmasked path. | P0 |
| QL-05 | Load settings shown as a short summary with safe defaults (explicit assignment-rule choice, no nulls written, no audit fields); "Advanced" expands the full LDS panel. | P0 |
| QL-06 | "Open in workbench" at any step carries the same artifacts, mapping and plan draft; nothing is re-imported. | P1 |
| QL-07 | Saved Quick Load templates (object, operation, mapping, settings) per environment, re-verified against current metadata on reuse. | P1 |
| QL-08 | Step 4 (Check) shows the Load Advisor's summary for the plan (§11.8), read-only. | P0 (MVP) |

## 4. Architecture

### 4.1 Principles

1. UI, business logic, processing engines and external systems are separate layers.
2. Core engines import no PySide6 modules and are independently testable.
3. Raw data is immutable; transformed versions and approved artifacts are separate.
4. A privacy-protected artifact is released only through a policy gate. No silent fallback to an unmasked dataset.
5. No implicit Salesforce writes; all writes use a reviewed, versioned execution plan.
6. Persistent state enables safe restart, and each kind of state has one store (§5.4): UI preferences in a TOML file, registry and workspace metadata in SQLite, working data in one DuckDB database per workspace, secrets in the OS keyring. Credentials, keys and sensitive mapping keys are never stored in SQLite, DuckDB or the preferences file.
7. The desktop UI and the headless CLI are two clients of the same application services; neither has a capability or a bypass the other lacks (CLI-01).
8. Advice is read-only. The Load Advisor (§11.8), and any later model-backed help, recommends and explains; it never creates, approves or runs a plan by itself.
9. Local query is read-only and never shows more than the Data Explorer would (§6.1). Anything that leaves the app is an export under the export policy, whatever screen it started from.

```mermaid
flowchart TB
    UI[PySide6 desktop UI] --> APP[Application services and command handlers]
    CLI[Headless CLI from M1] --> APP
    SDK[Future SDK; MCP server in 0.5.0] -.-> APP
    APP --> WORK[Workspace and artifact service]
    APP --> REG[Client and environment registry]
    REG --> META
    REG --> KEYS
    REG --> SF
    APP --> JOB[Job orchestrator and event bus]
    APP --> SQLC[Read-only SQL console, V1]
    SQLC --> DATA
    UI --> PREFS[preferences.toml: UI preferences only]
    CLI --> PREFS
    APP --> ENG[Core engines]
    subgraph Core[UI-independent core]
        ENG --> PROF[Profiling]
        ENG --> TRANS[Transformation and recipes]
        ENG --> PRIV[Privacy and identity mapping]
        ENG --> MAP[Mapping and schema validation]
        ENG --> REC[Reconciliation]
    end
    JOB --> SF[Salesforce connector]
    MAP --> SF
    SF --> API[Salesforce API router and adapters]
    WORK --> STORE[Managed local artifact store]
    JOB --> META[SQLite: registry.sqlite and workspace state.sqlite]
    WORK --> META
    PROF --> DATA[Polars and DuckDB: data.duckdb per workspace]
    TRANS --> DATA
    PRIV --> DATA
    PRIV --> KEYS[OS keyring / approved secret provider]
    SF --> KEYS
    DATA --> STORE
```

### 4.2 Execution model

Qt main thread handles rendering, commands and lightweight view models. Worker threads handle I/O; CPU-heavy work executes through bounded workers or separate processes when beneficial. A worker never manipulates widgets directly. Progress, failure, cancellation and result events cross a typed signal/event boundary. Long operations have resource limits and cooperative cancellation; cancellation does not imply rollback of remote writes.

Data access uses lazy Polars scans and DuckDB for SQL-style queries and joins where justified. Avoid copying entire tables between engines. Define one primary representation per pipeline stage, using Arrow interchange only when necessary. Use a virtualized `QAbstractTableModel` with bounded page/cache sizes. Do not create one widget per cell.

### 4.3 Trust boundaries

```mermaid
flowchart LR
    subgraph Source[Authorized source boundary]
        SRC[Production or legacy system]
        FILE[Approved local input file]
    end
    subgraph Host[Approved desktop host]
        RAW[Restricted raw artifact]
        ENGINE[Local privacy and transform engine]
        KEY[Protected key store]
        SAFE[Approved masked artifact]
        GATE[Privacy and destination gate]
        RAW --> ENGINE
        KEY --> ENGINE
        ENGINE --> SAFE
        SAFE --> GATE
    end
    subgraph Target[Salesforce destination]
        SB[Verified sandbox org]
    end
    SRC -->|Authorized extraction over TLS| RAW
    FILE --> RAW
    GATE -->|Approved masked payload only| SB
    ENGINE --> AUDIT[Redacted audit metadata]
```

The application cannot make an unmanaged or compromised endpoint safe. Production extraction must be approved by the client; controlled host, access and retention are deployment prerequisites.

## 5. Workspace and data contracts

### 5.1 Workspace model

Each workspace represents a migration or local data-preparation project. Connected workspaces belong to exactly one client; unassigned offline workspaces cannot execute connected operations. Environment registry entries are global to the local application installation, stored in the app-level `registry.sqlite`, and accessed through client-scoped services. Workspace metadata and the job journal are stored in each workspace's `state.sqlite`; working tables live in the workspace's own DuckDB database (§5.4). Large datasets live in managed, separately protected artifacts. Use immutable artifact IDs, checksums, schema fingerprints and lineage to detect changes. Retain only the data necessary for the selected operation and retention policy.

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : owns
    ORG_FAMILY ||--o{ ENVIRONMENT : groups
    ENVIRONMENT ||--o{ ENV_BINDING : versions
    ENVIRONMENT ||--o{ CONNECTION_PROFILE : authorizes
    CLIENT ||--o{ WORKSPACE : owns
    WORKSPACE ||--o{ DATASET : contains
    DATASET ||--o{ ARTIFACT : versions
    WORKSPACE ||--o{ RECIPE : owns
    RECIPE ||--o{ RECIPE_STEP : defines
    WORKSPACE ||--o{ PRIVACY_POLICY : owns
    WORKSPACE ||--o{ MAPPING : owns
    WORKSPACE ||--o{ CONNECTION_REF : references
    ARTIFACT ||--o{ VALIDATION_RUN : evaluated_by
    WORKSPACE ||--o{ EXECUTION_PLAN : prepares
    EXECUTION_PLAN ||--o{ JOB : creates
    JOB ||--o{ JOB_RESULT : records
    JOB ||--o{ AUDIT_EVENT : emits
    WORKSPACE {
        string id PK
        string name
        string classification
        string retention_policy
    }
    ARTIFACT {
        string id PK
        string dataset_id FK
        string classification
        string sha256
        string schema_hash
    }
    EXECUTION_PLAN {
        string id PK
        string artifact_id FK
        string target_org_id
        string target_environment_id FK
        string target_binding_id FK
        string target_profile_id FK
        string operation
        string plan_hash
    }
    JOB {
        string id PK
        string remote_job_id
        string state
        string plan_id FK
    }
```

Entity relationships are conceptual; foreign-key and versioning details are implementation decisions. The job journal stores counts and references to protected result artifacts rather than raw record values.

### 5.1.1 Environment registry contracts and persistence

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : contains
    ORG_FAMILY ||--o{ ENVIRONMENT : contains
    ENVIRONMENT ||--o{ ENV_BINDING : versions
    ENVIRONMENT ||--o{ CONNECTION_PROFILE : has
    CLIENT ||--o{ WORKSPACE : owns
    CLIENT {
        uuid id PK
        string display_name
        string policy_ref
        string status
    }
    ORG_FAMILY {
        uuid id PK
        uuid client_id FK
        string display_name
        string status
    }
    ENVIRONMENT {
        uuid id PK
        uuid org_family_id FK
        string alias
        string expected_type
        string access_policy
        string status
    }
    ENV_BINDING {
        uuid id PK
        uuid environment_id FK
        string verified_salesforce_org_id
        string verified_type
        string instance_url
        datetime verified_at
        int version
    }
    CONNECTION_PROFILE {
        uuid id PK
        uuid environment_id FK
        string auth_method
        string oauth_registration_ref
        string cli_alias_ref
        string secret_ref
        string verified_user_id
        string status
    }
    WORKSPACE {
        uuid id PK
        uuid client_id FK
        string display_name
    }
```

Registry tables in `registry.sqlite` use foreign keys, transactional changes, schema migrations, case-insensitive sibling alias uniqueness and a partial unique index enforcing at most one active production-designated leaf per org family. Once connected, also enforce the verified production-role constraint; a mismatch between declared and verified type blocks activation. Detect duplicate active org bindings within and across clients and require explicit resolution rather than silently creating an alias. Use canonical Salesforce IDs for comparison. The client hierarchy is an organizational model, not authoritative evidence of Salesforce sandbox ancestry.

An environment's immutable binding history records the verified org identity and type. `auth_method` is one of `eca_pkce`, `connected_app_pkce`, `sf_cli_delegated`, `jwt_bearer`, `device_flow` or `client_credentials` (CON-01, CON-08, CON-09, CON-11, CON-12; the last two only if V1 evaluation adopts them); there is no password-based value (CON-13); `cli_alias_ref` names the Salesforce CLI alias or username for delegated profiles and is not a credential. Credential profiles hold only opaque secret references; each live session validates the selected binding and authenticated user before use. Scope keyring references by client, environment and profile; masking identity keys are separately scoped by client and approved project/policy. Persist no credentials in the registry export. Archive operations keep historical execution metadata accessible under the same client policy.

Plans capture source/target client, environment, binding, verified Salesforce org ID, profile, API version and policy version where applicable. Offline mode may omit source binding, but connected writes always require a target binding. Bind these into the immutable plan hash. API workers receive immutable connection contexts rather than reading global UI selection. A reconnect to the same verified binding may resume monitoring under the approved identity; changing org or identity requires a new approval/plan as appropriate. Never blindly replay an uncertain remote submission.

### 5.2 Dataset semantics

- Assign immutable local row lineage IDs at import; propagate or explicitly record lineage through filters, deduplication and joins. Never send internal IDs as unmapped Salesforce fields.
- Keep raw lexical values for identifiers, leading zeros, CSV blanks and ambiguous types. Type inference proposes conversions rather than overwriting originals.
- Distinguish missing column, empty string, null and explicitly clear-field intent. Serialize according to the selected API's documented semantics; do not treat these as interchangeable.
- Store imported source file checksum, parsing options (encoding, delimiter, header, quote, locale), schema and version. Reject malformed records or place them into a quarantined artifact with diagnostics.
- Label artifacts `RAW_RESTRICTED`, `DERIVED_RESTRICTED`, `MASKED_UNVERIFIED`, or `MASKED_APPROVED`. Classification does not prove anonymization.
- Record source and output counts, row removal reason, step version and policy version. No raw values in default audit reports.

### 5.3 Portable workspace contents

```text
workspace/                   # default <data dir>/clients/<client-uuid>/workspaces/<workspace-uuid>/ (§5.4)
  project.json               # non-secret settings and version references
  recipes/                   # declarative transformation specifications
  policies/                  # privacy rules, never secret keys
  mappings/                  # field maps and schema fingerprints
  queries/                   # saved SQL console queries (§6.1, V1); bundled only if picked
  state.sqlite               # workspace metadata, artifact index, lineage, job journal, audit events
  data.duckdb                # working tables, joins, staging; encrypted per ENC-02 in V1 strict mode
  tmp/                       # DuckDB spill and console snapshots; cleaned at startup recovery
  artifacts/                 # restricted; managed storage abstraction
  reports/                   # redacted reports unless explicitly authorized
```

A shareable workspace bundle contains configuration only by default, never raw files, result payloads, tokens, masking maps or secrets, and never `state.sqlite`, `data.duckdb` or `tmp/`. Relative paths are validated against traversal. Importing a recipe or policy must not run arbitrary code, shell commands or network calls.

### 5.4 Storage layout (new in v0.6)

v0.5 said the registry is global to the installation (§5.1) but showed only a per-workspace `state.sqlite` (§5.3). v0.6 makes the split explicit: one store per kind of state, each with one job. Locations use `platformdirs` [S36]; on Windows its config and data folders are under `%LOCALAPPDATA%` (local, not roaming), on macOS under `~/Library/Application Support/`. The exact folder name follows the product name review (TBC).

| Store | Where | Holds | Never holds | Protection |
|---|---|---|---|---|
| `preferences.toml` | Platform user config folder | Global UI preferences: theme, font scale, window and dock layout, grid page size, default import options, other UI defaults; `schema_version` | Paths, file names, client, org, environment or workspace names or IDs, usernames, org IDs, instance URLs, queries, secrets, record values | Owner-only permissions; plain text by design so it can be read, diffed and attached to a bug report |
| `registry.sqlite` | Platform user data folder | Clients, org families, environments, bindings, connection profiles (secret references only), workspace index, client-scoped recents, per-client UI state (expanded tree nodes, last selection) | Tokens, keys, passwords, record values | Owner-only permissions; plain SQLite tested to hold no record values or secrets (ENC-06) |
| `state.sqlite` | Each workspace folder | Workspace metadata, artifact index, lineage, job journal, audit events (including SQL console fingerprints) | Record values, SOQL or SQL literals, tokens, keys | As above (ENC-06) |
| `data.duckdb` and `tmp/` | Each workspace folder | Working tables, joins, profiling, masking working sets, staging, console snapshots | Secrets, keys, other workspaces' or clients' data | One per workspace; encrypted per ENC-02 in V1 strict mode; interim MVP rule in §18.2 |
| `artifacts/` | Each workspace folder | Immutable artifacts: imports, Parquet, result files, reports | Secrets, keys | ENC-03 and ENC-04 per DEC-04 |
| OS keyring | Windows Credential Manager, macOS Keychain, or a client-approved provider | Refresh-token references, JWT keys, wrapped data-encryption keys, masking HMAC keys | Anything that is not a secret | OS-protected; namespaced by client, environment and profile (§5.1.1) |
| Logs | Platform user log folder | Structured, redacted events (§13 Logging) | Payloads, literals, tokens, record values | Owner-only permissions; retention per §13 |

| ID | Requirement | Priority |
|---|---|---|
| STO-01 | Each kind of state lives in exactly one store in the table above. No store is used for another store's job; in particular no secret is written anywhere but the keyring, and no record value is written to a SQLite store or the preferences file. | P0 (M0) |
| STO-02 | `preferences.toml` is read with the standard library `tomllib` and validated by a versioned Pydantic model that rejects unknown keys. Writes are atomic (temp file, then replace). An unreadable or invalid file is renamed with a `.bak` suffix and timestamp, the app starts with defaults and says so. Deleting the file (or **Reset preferences**) resets preferences and nothing else. | P0 (M1) |
| STO-03 | `preferences.toml` holds only keys on its schema's allowlist, none of which can carry a path, a name, an ID, a URL or free text from data. A test scans the written file after a two-client session for paths, client and workspace names, org IDs, usernames, URLs, tokens and record values (AC-38). | P0 (M1) |
| STO-04 | Precedence for a setting: command-line option, then `DLPP_*` environment variable, then `preferences.toml`, then the built-in default. A preference can never loosen a client policy or a safety rule (reveal, strict mode, read-only environments, the production acknowledgement, retention); where both apply, the stricter wins. | P0 (M1) |
| STO-05 | `registry.sqlite` is app-level, opened only by the registry services, with foreign keys, transactional changes and schema migrations (§5.1.1). Access is client-scoped through those services. | P0 (M0) |
| STO-06 | Each workspace has its own `state.sqlite` with its own schema version and migrations. A workspace folder can be moved or archived as a unit; the registry's workspace index records its path and verifies its workspace ID and client on open. | P0 (M0) |
| STO-07 | Each workspace has one `data.duckdb`, opened read-write only by the app's workspace service, with spill files in the workspace `tmp/` folder. No connection ever attaches another workspace's or client's database. Startup recovery removes orphaned spill files and console snapshots. | P0 (M0) |
| STO-08 | **Recents.** Recent workspaces and files are stored in `registry.sqlite`, scoped to a client (or to "Unassigned" for offline workspaces), and shown only while that client is active (ENV-09, AC-22). Entries reference workspace and artifact IDs; a file path is kept only for a source file the user opened from outside the workspace. Settings offers **Clear recents** (per client and all) and **Remember recents** (default on); a client policy can turn recents off for that client. Recents never go in `preferences.toml`, because file and folder names often contain client names. | P0 (M1) |
| STO-09 | Default workspace folders are named by UUID (`clients/<client-uuid>/workspaces/<workspace-uuid>/`), so paths in logs, crash reports and recents do not reveal client names. A user may choose another location; the app then warns that the folder name is visible to the operating system and backups. | P0 (M0) |
| STO-10 | A support bundle may include `preferences.toml`, the schema version of each store and redacted logs. It never includes `registry.sqlite`, `state.sqlite`, `data.duckdb`, `tmp/` or artifacts (AC-17). | P1 |

**Why TOML and not QSettings.** Venkat's desktop standard (Profile D) recommends `QSettings` for non-secret preferences. ADR-017 records a deliberate deviation, accepted by Venkat on December 12, 2026 (DEC-17): the headless CLI shares some defaults and must not import PySide6 (§15.1); a TOML file can be read, diffed, backed up and attached to a bug report on both platforms, whereas `QSettings` on Windows writes to the registry by default; and preferences can be tested without Qt. Qt window state (`saveGeometry`, `saveState`) is stored base64-encoded in a `[window]` table.

## 6. Data explorer and profiling

| ID | Requirement | Priority |
|---|---|---|
| EXP-01 | Import CSV and XLSX; sheet selection, encoding and delimiter controls; Parquet by V1 | P0 |
| EXP-02 | Preview, search, filter, sort, column visibility; virtualized table | P0 |
| EXP-03 | Counts, null/blank counts, inferred types, unique counts, duplicate counts | P0 |
| EXP-04 | Numeric summaries, quantiles, categorical frequencies, string lengths, date range | P0 |
| EXP-05 | Charts and issue drill-down to affected rows; clear sampled/exact labels | P0 |
| EXP-06 | Detect all-null, constant, high-cardinality, suspiciously mixed-format and candidate ID columns | P0 |
| EXP-07 | Outliers using configurable IQR or robust statistics; never auto-delete | P1 |
| EXP-08 | Dataset comparison, correlations, drift and advanced summaries | P1 |

A recommendation to exclude an empty or constant column is advisory: it may be a required field, business flag, integration key or explicit clearing instruction. A target field that is non-writable for the current operation can be excluded from the payload, without deleting the source column.

Profile computes exact row and null counts for supported sources when feasible; approximate distinct counts or sampled distributions must be labeled with the method and sample size. Sensitive field distributions may themselves disclose values: default reports show redacted or aggregate data. Charts include histograms, missingness bars, categorical frequency, duplicate groups and before/after summaries; scatter/correlation are secondary.

### 6.1 Local data query (new in v0.6)

People who explore data want to ask it questions in SQL. v0.6 answers that inside the app's own controls instead of bundling a notebook server.

**Why Jupyter is not bundled.** Three reasons, recorded in ADR-018:

1. **Installer size and signing.** A Jupyter server, kernel and front end add a large, fast-moving dependency tree to both installers, each piece to sign, notarize, license-review and patch (§17).
2. **Masking and audit bypass.** A general Python kernel can read any file the user can, including restricted artifacts, other clients' folders and the DuckDB database directly, and can send data anywhere. That walks around the privacy gate (§8.6), client isolation (ENV-09), redacted logging (§13) and export controls. No setting inside Jupyter can restore those guarantees.
3. **Support.** A local server means ports, tokens, kernels, browser launch and per-machine Python environments: a support burden unrelated to loading data, and a new local attack surface.

Instead: a read-only **SQL console** in V1, an **Open in notebook** export in V2, and later an option to launch a notebook tool the user already has. In every case the rule is the same: **the console never shows more than the Data Explorer would show the same user in the same workspace**, and anything that leaves the console is an export.

#### 6.1.1 SQL console (V1)

| ID | Requirement | Priority |
|---|---|---|
| SQL-01 | A **SQL console** screen per workspace: SQL editor with highlighting and autocomplete of console views and columns, results in the virtual grid (EXP-02) with paging, a cancel button and saved queries. It reuses the SOQL workbench's editor, grid and export components (§9.2). | P0 (V1, 0.6.0) |
| SQL-02 | **Read-only.** Only one statement per run, of these kinds: `SELECT` (including `WITH`), `EXPLAIN`, `DESCRIBE`, `SUMMARIZE`, `SHOW`. Anything else (DDL, DML, `COPY`, `ATTACH`, `INSTALL`, `LOAD`, `SET`, `PRAGMA`, `CALL`, `EXPORT`) is refused before execution with a plain message. Read-only is enforced by the engine (§6.1.2), not only by parsing the text. | P0 |
| SQL-03 | **No way out.** The console's DuckDB instance has external access turned off (no file reads or writes, no `COPY`, no `ATTACH` of other databases, no HTTP), extension autoinstall and autoload off, no `INSTALL` or `LOAD`, the local file system disabled after its input is open, and its configuration locked, in the order DuckDB recommends [S33]. The console can reach no file, database or network location other than its own input. | P0 |
| SQL-04 | **Inputs are console views only.** The app builds named, read-only console views of the current workspace's datasets. The console never sees another workspace or another client's data (ENV-09), and never sees masking keys, identity-vault or pseudonymization maps (§8.4), keyring material, `registry.sqlite` or `state.sqlite`. | P0 |
| SQL-05 | **Masking and reveal.** Console views follow the Data Explorer's visibility for the same user and workspace. In strict privacy mode (V1 with the privacy studio) views expose masked artifacts only (`MASKED_APPROVED`; `MASKED_UNVERIFIED` labeled as such). `RAW_RESTRICTED` and `DERIVED_RESTRICTED` data appear only where the client policy allows raw reveal, after the same explicit reveal action as the Data Explorer, recorded without values. A preference can never widen this (STO-04). | P0 |
| SQL-06 | **Resource limits.** Each run has a memory limit, thread count, temp-space cap and wall-clock timeout, all within client policy, and can be canceled at any time. Results reach the grid in pages; the full result is never held in the UI. DuckDB notes that its own caps do not fully prevent denial of service [S33], so the console runs in a separate process the app can stop (§6.1.2). | P0 |
| SQL-07 | **Every run is audited, without values.** Each run writes an audit event to the workspace `state.sqlite`: query fingerprint (normalized, every literal replaced by a placeholder) and its hash, console views read, row count, duration, outcome, reveal flag and local user. Raw SQL text with literals and result values are never written to the audit, logs or crash reports (§13 Logging). | P0 |
| SQL-08 | **Saved queries and history.** Saved queries are `.sql` files in the workspace `queries/` folder. Saving warns that literals are stored as written, since a literal can be a record value. Saved queries are excluded from shareable bundles unless picked one by one, and the bundle export flags any literal. Session history is kept in memory only and cleared when the workspace closes. | P0 |
| SQL-09 | **Results that leave are exports.** Export to a file uses the restricted export path with a manifest (query fingerprint, views read, row count, artifact hash) and the highest classification among the views read. Saving a result inside the app creates a new `DERIVED_RESTRICTED` artifact (or masked artifact if every input was masked) with lineage. Copy to clipboard follows the §13 UI rule: masked or blocked in strict mode. | P0 |
| SQL-10 | **CLI parity.** `dlpp sql` (CLI-10) runs the same service under the same rules. | P0 (with SQL-01) |
| SQL-11 | **Spike gate.** The console ships only when the enforcement spike (§6.1.2) shows SQL-02 to SQL-04 holding under AC-37. If any guarantee cannot be enforced, the console slips; it never ships with weaker enforcement. | P0 |

#### 6.1.2 Console enforcement (spike before build)

| Option | How | Strengths | Limits |
|---|---|---|---|
| 1. Same process, parsed allowlist | Statement allowlist plus a function denylist on a cursor of the workspace connection | Simple; no copy of data | A parser or denylist miss gives the full workspace connection, including writes and file functions; rejected as the primary control |
| **2. Child process over a console snapshot (recommended)** | At console open or refresh, the app materializes the console views into a snapshot database in the workspace `tmp/` folder (encrypted with a per-session key in strict mode; the key passes to the child over a pipe, never in arguments or environment). A child process opens the snapshot read-only, then turns external access off, disables the local file system and locks its configuration [S33]. Results return to the app in pages. | Engine-level read-only; no path to other files, databases or the network; the app can kill a runaway query; the snapshot holds only what SQL-04 and SQL-05 allow | Snapshot time and disk for large datasets (cap and column choice needed); snapshot is stale until refreshed, and the UI says when it was taken |
| 3. Child process attaching `data.duckdb` read-only | Child attaches the workspace database read-only | No copy | DuckDB allows one read-write process or several read-only processes per file [S34]; whether a read-only child can run while the app holds its read-write connection is not documented (TBC), so the console would pause during app writes; views still need per-column filtering for SQL-05 |

Spike items (TBC): how to classify statements before execution with the DuckDB Python API; whether `ENCRYPTION_KEY` and `READ_ONLY` combine on `ATTACH`; whether attaching the snapshot before turning external access off then locking works as expected; a snapshot size cap that keeps console open under the §14 responsiveness target.

#### 6.1.3 Open in notebook (V2) and launching a user's own tool (later)

| ID | Requirement | Priority |
|---|---|---|
| NBK-01 | **Open in notebook** writes a notebook (Jupyter `.ipynb` or marimo `.py`) and a DuckDB snapshot of the chosen console views to a folder the user picks. The notebook opens the snapshot with `duckdb.connect(<relative path>, read_only=True)`; for marimo it defines that connection as a Python variable, which marimo's SQL cells can select [S35]. The notebook has no outputs, keys, tokens, org details or absolute paths. | P1 (V2) |
| NBK-02 | Notebook export **is an export**: same export policy, manifest, classification label and audit event as SQL-09. In strict privacy mode only `MASKED_APPROVED` data can be exported; raw data needs a client policy that allows raw export and an explicit confirmation naming the classification. | P1 (V2) |
| NBK-03 | If the client policy requires encrypted exports, notebook export is unavailable for that client, because a notebook cannot hold the key safely. The UI says why. | P1 (V2) |
| NBK-04 | **Nothing bundled.** The app installs no Jupyter, marimo, kernel or Python environment. It writes files and shows where they are. Whether to depend on `nbformat` or write `.ipynb` JSON directly is TBC. | P1 (V2) |
| NBK-05 | **Launch a user-installed tool (later).** "Open with…" may launch a Jupyter or marimo already on the user's machine, only on explicit action, showing the exact command first, passing no secret, and never installing anything. The app's controls end at the export; the UI says so. | P2 (later) |

## 7. Data preparation and recipes

### 7.1 Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| PREP-01 | Trim, normalize, case conversion, replace, regex, split, concatenate | P0 |
| PREP-02 | Rename, reorder, exclude, derive and cast columns with explicit error policy | P0 |
| PREP-03 | Null/blank handling, explicit fill values and row filters | P0 |
| PREP-04 | Exact duplicates by row or configured business key; review survivor and conflicts | P0 |
| PREP-05 | Dates, time zones, decimals, categorical value maps and locale controls | P0 |
| PREP-06 | Applied steps, preview diff, edit/reorder, undo/redo, replay | P0 |
| PREP-07 | Join / enrich with cardinality and unmatched-key diagnostics | P0 by V1 |
| PREP-08 | Fuzzy duplicate candidates using blocking and similarity; human approval before merge/drop | P1 |
| PREP-09 | Export clean CSV/Parquet and native-loader-compatible mapping where verified | P0 by V1 |

Never silently discard a duplicate group with conflicting values. Survivor rules may select latest by configured timestamp, non-null priority, explicit source precedence or manual choice; ties require a defined deterministic rule. Fuzzy similarity identifies candidates, not truth.

### 7.2 Recipe model

Every transformation is a typed command with version, inputs, outputs, parameters, preconditions and error strategy (`block`, `quarantine`, or explicitly authorized `skip`). Re-running a recipe against new input produces a new immutable artifact and validation run. A changed step invalidates dependent previews, privacy approvals and execution plans.

```yaml
schema_version: 1
recipe_id: contact-preparation
name: Contact import preparation
steps:
  - id: trim-name
    op: trim
    version: 1
    columns: [FirstName, LastName]
  - id: email-format
    op: normalize_email
    version: 1
    column: Email
    on_error: quarantine
  - id: deduplicate
    op: deduplicate_exact
    version: 1
    keys: [LegacyContactKey]
    survivor: latest_by
    order_by: SourceUpdatedAt
    on_conflict: block
  - id: payload-exclusions
    op: exclude_from_payload
    version: 1
    columns: [SourceUpdatedAt, LegacyAuditNote]
```

Email normalization must not assume that all local parts are case-insensitive; domain normalization and optional business-specific rules are separate. `exclude_from_payload` marks columns for export omission rather than physically deleting them from the internal dataset or lineage context.

```mermaid
flowchart LR
    RAW[Immutable input] --> S1[Step 1: normalize]
    S1 --> S2[Step 2: deduplicate]
    S2 --> S3[Step 3: enrich]
    S3 --> D[Versioned output]
    S1 -.-> P[Preview and diagnostics]
    S2 -.-> P
    S3 -.-> P
    R[Versioned recipe] --> S1
    R --> S2
    R --> S3
```

## 8. Privacy Studio

Privacy Studio is a product pillar, not a cosmetic extension. Its purpose is to help authorized users produce safer, useful test data while preserving the relationships needed by business processes. The tool does not guarantee that masking makes data legally anonymous.

### 8.1 Discovery and classification

| ID | Requirement | Priority |
|---|---|---|
| PRV-01 | Detect candidate sensitive fields using column names, patterns and dictionaries | P0 |
| PRV-02 | Incorporate available Salesforce sensitivity/compliance metadata | P0 by connected V1 |
| PRV-03 | Display detection evidence, confidence, type and user classification override | P0 |
| PRV-04 | Require classification and policy coverage for every outgoing field in strict mode | P0 |
| PRV-05 | Full-output scan for supported structured detectors; do not rely solely on sampling | P0 |
| PRV-06 | Free text: exclude, null, whole-field redact or explicitly approved handling; local NER later | P0 |
| PRV-07 | Discover embedded PII/PHI using optional local NER and custom recognizers | P1 |

Supported categories: names, SSN, TIN/EIN, ITIN, phone, email, postal address, birthdate, government identifiers, member/MRN/policy IDs, financial account numbers, usernames, IP addresses, URLs, geographic data, financial attributes, health conditions and diagnoses (from 0.6.0, INT-152) and free-text narratives. Detection recognizes candidate formats, not whether an identifier is legally assigned. Country and field context are required for ambiguous identifiers. Unknown binary, encrypted, nested or unsupported content is blocked or excluded in strict mode; attachments are not supported in V1.

A detector result contains `field_id`, category, detector ID/version, confidence, match count, scanned count, and redacted evidence. Users can add custom aliases and patterns with bounded runtime. Detection is not proof of absence of PII: even a full scan has false negatives. Classification decisions are reviewable and bound to schema and artifact versions.

### 8.2 Masking strategies

| Strategy | Example | Safeguards |
|---|---|---|
| Drop / null | Unneeded free text or identifier | Validate field requiredness; drop from payload where possible |
| Fixed redaction | `[REDACTED]` | Not for unique fields unless constraints permit |
| Synthetic substitution | Names, coherent address, test identity | Stable entity key; approved fixtures; avoid real contact channels |
| Deterministic tokenization | Member ID / external ID | Keyed domain separation, collision handling, target uniqueness |
| Format-aware synthetic ID | TIN, SSN, EIN, MRN | Client-approved non-assigned test fixtures or namespace; never claim random IDs are safe |
| Date shifting | Admission and discharge dates | Same offset per defined entity; preserve chronology; not Safe Harbor by itself |
| Generalization | Age band, year, region | Policy-specific granularity; evaluate rare combinations |
| Numeric perturbation / bucketing | Income or claim amounts | Business constraints and explicit loss of statistical accuracy |
| Shuffling | Selected non-identifier attributes | Deferred until privacy and relationship risks assessed |
| Free-text redaction | Narrative or notes | Conservative fallback to dropping/nulling; local NER not a guarantee |

### 8.3 US identifiers and contact safety

A nine-digit number is not automatically a TIN. Use explicitly selected identifier subtypes and client-approved test values. Where a target validation rule requires realistic or checksum-valid values, the product must report an incompatibility if safe fixtures are unavailable, rather than generating arbitrary real-looking identifiers. Unique synthetic namespaces must be checked against target records where appropriate. Do not promise an unassigned TIN/EIN range unless independently verified for that subtype.

Email should use reserved non-deliverable domains such as `example.invalid`, or an explicitly approved organization-controlled sink for testing delivery. Phone numbers should use an appropriate documented test range (for US fictional examples, only the reserved 555-0100 through 555-0199 range where suitable), approved sink or blank; do not generate random live numbers. Addresses use approved fictional/test fixtures and should remain internally consistent across street, city, state and ZIP when required. A plausible generated address can inadvertently correspond to a real location. Sandboxes must independently suppress outbound emails, SMS, calls, payment processing and production integrations; fake contact values alone are insufficient.

### 8.4 Referentially consistent pseudonymization

Masking scope is an explicit combination of client/project, policy version and identity namespace. Stable entities are resolved by an authoritative source ID, not by person name. Two people with the same name must not be treated as one identity. The same person across Contact, Case and Claim must receive consistent attributes where the policy requires that consistency.

```mermaid
flowchart LR
    C[Contact: stable member key] --> R[Canonical identity resolution]
    K[Case: member reference] --> R
    P[Policy: member reference] --> R
    CL[Claim: member reference] --> R
    R --> ID[Scoped identity token]
    SECRET[Secret key from key provider] --> ID
    ID --> G[Versioned synthetic identity generator]
    G --> MC[Masked Contact]
    G --> MK[Masked Case]
    G --> MP[Masked Policy]
    G --> MCL[Masked Claim]
```

Algorithm contract:

1. Canonicalize configured identifiers without losing semantic distinctions such as leading zeros. Reject missing/ambiguous identity keys for required cross-object policies.
2. Resolve aliases and references using approved mapping data. Never infer cross-object identity solely from fuzzy names or addresses.
3. Derive a domain-separated HMAC-SHA256 value using a high-entropy secret, namespace, entity key and strategy version. Use unambiguous length-prefixed or canonical encoding. A bare hash of an SSN/TIN is unacceptable.
4. Derive synthetic attributes or allocate tokens using deterministic, versioned rules. Pin fixture/generator versions. Avoid global random state; execution order and thread count must not alter results within the declared scope.
5. Detect truncation and token collisions. For fields with uniqueness requirements, use protected, persistent allocation state and deterministic collision handling. Block when the available domain is exhausted. Verify target namespace conflicts where applicable.
6. Preserve references through explicit source-key to synthetic-key or target-ID mapping. Do not upload source Salesforce IDs as target lookup IDs across orgs.
7. Keep secret keys and reversible/correlatable mapping state outside ordinary reports and bundles. Destroy or retain them only according to approved policy; rotation creates a new explicit namespace unless an approved migration strategy exists.

HMAC-based stable tokens remain pseudonyms, can enable linkage, and may be vulnerable if secrets are exposed or an attacker can query the mapping. Do not advertise the result as irreversible anonymity. Separate clients and environments by default; sharing a namespace across sandbox refreshes requires a documented, approved use case.

### 8.5 Example masking policy

```yaml
schema_version: 1
policy_id: healthcare-sandbox
policy_version: 1
mode: strict_sandbox
identity_namespace: client-project-qa-v1
key_ref: workspace-keyring/qa-mask-v1
unknown_field_action: block
free_text_default: drop
allow_raw_export: false
objects:
  Contact:
    identity_key: LegacyMemberKey__c
    fields:
      LegacyMemberKey__c:
        classification: sensitive_identifier
        strategy: deterministic_token
        token_domain: member
        unique: true
      FirstName:
        classification: direct_identifier
        strategy: synthetic_first_name
      LastName:
        classification: direct_identifier
        strategy: synthetic_last_name
      Tax_ID__c:
        classification: government_identifier
        strategy: approved_test_fixture
        fixture_set: client-approved-tin-v1
        on_exhaustion: block
      Email:
        classification: direct_identifier
        strategy: synthetic_email
        domain: example.invalid
      Birthdate:
        classification: quasi_identifier
        strategy: date_shift
        offset_days_min: -90
        offset_days_max: 90
      Description:
        classification: unstructured_sensitive
        strategy: drop
      Member_Status__c:
        classification: approved_business_attribute
        strategy: keep
  Case:
    identity_key: LegacyMemberReference__c
    fields:
      LegacyMemberReference__c:
        classification: sensitive_identifier
        strategy: deterministic_token
        token_domain: member
      Description:
        classification: unstructured_sensitive
        strategy: drop
```

This is a partial illustrative policy; it cannot pass strict coverage until **all** outgoing fields, including relationship fields and record type mappings, are classified and required-field effects are resolved. Key references are opaque references, not key material. Date shifting is illustrative test-data masking, not a HIPAA Safe Harbor profile.

### 8.6 Privacy gate and evidence

```mermaid
stateDiagram-v2
    [*] --> Unclassified
    Unclassified --> Classified: review schema and detection
    Classified --> PolicyApproved: approve complete policy
    PolicyApproved --> MaskedUnverified: execute masking
    MaskedUnverified --> Verified: full supported scan and checks pass
    MaskedUnverified --> Blocked: failure or unknown content
    Verified --> MaskedApproved: review evidence and freeze artifact
    MaskedApproved --> Released: verify hash, policy and destination at execution
    Blocked --> Classified: revise policy or input
    MaskedApproved --> Classified: artifact or policy changed
    Released --> [*]
```

The strict gate verifies artifact checksum, policy version, outgoing field coverage, masking execution completion, supported full-output checks, absence of unresolved required rules, uniqueness and configured referential constraints. Unexpected original-value matches are investigated with rules that account for legitimate non-sensitive overlaps; do not rely solely on string equality. Reports include counts by category, transformation status, unresolved findings, scan scope/limitations, exclusions, reviewer and policy fingerprint. A redacted report is not proof of regulatory compliance.

Any edit, rejoin, lookup enrichment or retry after masking invalidates relevant approval unless performed against the frozen artifact without changing payload. Revalidate the final outgoing bytes, not just an earlier table version. Strict mode provides no one-click override that releases unreviewed raw data. Store the payload as an immutable approved artifact; prevent execution from substituting source paths.

### 8.7 Industry starter policies

Ship templates as editable proposals, disabled until reviewed: general CRM (Contact/Lead/Account), healthcare (patient/member, MRN, claims, notes), financial services (TIN, income, banking identifiers), insurance (policy/claim/beneficiary), public sector (citizen identifiers, household and eligibility data). Templates cannot infer a client's custom schema or regulatory requirements. Community contributions must use synthetic examples only.

## 9. Salesforce connectivity and schema intelligence

### 9.1 Authentication and connection profiles

- CON-01: OAuth authorization code flow with PKCE through the system browser; use an approved redirect URI and validate state, issuer/instance and callback. Prefer client-managed External Client Apps (ECAs); existing approved Connected Apps may be supported. Salesforce restricts new Connected App creation beginning Spring '26 [S10]. Public desktop clients must not embed a confidential client secret. Validate loopback redirect support and org policies in an early integration spike; do not invent a bypass for MFA, SSO or device controls.
- CON-02: Support named connection profiles under Environment Manager leaves, My Domain, production and sandbox login contexts; honor proxies and enterprise trust stores without disabling TLS validation.
- CON-03: Store credentials via an OS-backed keyring or approved provider; fail securely if no secure backend is available. Use least-privilege scopes; revoke/disconnect and clear cached authentication on request. Never save passwords, session IDs or tokens in logs, project files or URLs displayed to users.
- CON-04: Verify org ID, authenticated user, permissions, environment and API version after authentication. Determine sandbox status via a permitted authoritative org query (e.g., `Organization.IsSandbox`); do not trust hostname or profile label alone. Unknown environment blocks strict-mode writes. Production loads are allowed (INT-148, Dec 26, 2026): approving one needs "I understand this is a production load" ticked in the app, or `yes` typed at the terminal, as well as the short code, and the approval record keeps it; the gate refuses a production load whose approval lacks it. A read-only environment refuses every load. Privacy masking writes to production remain disallowed: strict workspaces never load to production (REL-03).
- CON-05: Discover supported versions using `/services/data/`, pin a tested version per connection/operation, use `/limits` and response limit headers where available. Capability registry includes object-level support, permissions, versions, operation, transaction scope, and serializer behavior. Never silently downgrade an API if semantics change.
- CON-06: Read metadata with an org/user/API-version scoped cache; invalidate on refresh, schema drift or changed permissions. Revalidate critical schema and destination before submission.
- CON-07: Pin an immutable client/environment/binding/profile context for each operation. A mismatch between expected and verified org type or ID must block execution; switching the UI context cannot change a running job. Implement explicit rebind and refresh invalidation per ENV-12.

#### 9.1.1 Sign-in methods (fallback new in v0.4; device flow, client credentials and exclusions new in v0.5)

An ECA must be created or installed by each client's admin, which often blocks a consultant on day one. Additional authentication methods are therefore supported. Both produce an ordinary connection profile under an Environment Manager leaf and pass through the same verification (CON-04), binding (ENV-12, CON-07), keyring (CON-03) and production read-only (CON-04) rules. No method may bypass MFA, SSO, IP restrictions or connected-app policies.

| ID | Requirement | Priority |
|---|---|---|
| CON-08 | **Delegated Salesforce CLI login.** A profile may reference an org the user has already authorized in the Salesforce CLI (`sf`), by alias or username. At session start DataLoader++ invokes the CLI as a subprocess to obtain a current access token and instance URL (e.g., `sf org auth show-access-token --target-org <alias> --json`, which exists for non-interactive use [S14]; exact command and output contract pinned per tested CLI version, TBC in M0 spike). The token is held in memory only for the session, never written to the keyring, workspace, logs or plan; refresh is delegated back to the CLI. DataLoader++ never reads or copies the CLI's own credential files or refresh tokens. After obtaining the token, CON-04 verification runs and the result must match the leaf's binding before any use. | P0 (M3) |
| CON-09 | **JWT bearer for CI and headless runs.** A profile may use the OAuth 2.0 JWT bearer flow against a client-approved ECA with an uploaded certificate and admin pre-authorized users [S16]. The private key is referenced from the OS keyring or a CI secret store, never from the workspace, recipe, plan or command line. JWT profiles are labeled "non-interactive", are bound to one environment leaf and one verified username, and inherit production read-only. A JWT profile may only write where the client policy explicitly allows headless writes for that environment (CLI-06). | P1 (M3 read, M4 write) |
| CON-11 *(v0.5)* | **OAuth 2.0 device flow for browserless machines** (evaluate for V1). For a host with no usable browser (a locked-down VDI, a jump box, a terminal session), the app shows a verification URL and user code; the user approves on another device, and the app polls for the token. Requires a client-approved ECA with the device flow enabled (an ECA OAuth setting since API v60.0 [S30]); whether new orgs also block the device flow at org level by default is TBC. Refresh token in the OS keyring as for CON-01; CON-04 verification and leaf binding before any use; inherits production read-only. Adopt only if the V1 evaluation shows a client need that delegated CLI login (CON-08) cannot meet. | Evaluate (V1) |
| CON-12 *(v0.5)* | **OAuth 2.0 client credentials flow for server-to-server runs** (evaluate for V1). The ECA's consumer key and secret obtain a token that runs as an admin-chosen run-as (execution) user [S30, S32]. Because it needs a client secret, it is never offered as an interactive desktop sign-in and never embedded in the app: the secret comes from the OS keyring or a CI secret store, per client and environment leaf. Profiles are labeled "non-interactive", bound to one leaf and to the verified run-as user, and follow the same write rules as JWT profiles (CLI-06, DEC-06). The sample token response has no refresh token [S32]; token lifetime handling TBC. | Evaluate (V1) |
| CON-13 *(v0.5)* | **No username-password sign-in.** The OAuth 2.0 username-password flow is not supported in any form, and neither is SOAP `login()` with a username and password. Salesforce blocks the username-password flow by default in orgs created in Summer '23 or later and steers integrations to the client credentials flow [S31]; supporting it would also mean the app handling the user's password, which CON-03 forbids. No UI field, CLI option, configuration key or connection-profile schema accepts a password or security token; a test enforces this (AC-36). | P0 (MVP) |
| CON-10 | **Connected-app restrictions are surfaced, not worked around.** Since September 2025 Salesforce blocks most users from uninstalled connected apps unless the app is installed or the user holds "Approve Uninstalled Connected Apps" or "Use Any API Client" [S15]. This can affect the CLI's default connected app in client orgs. When authentication fails for this reason, show a plain message naming the likely cause and the admin action (install the app, or use an ECA profile); never suggest switching to another client ID to get around the policy. | P0 (M3) |

Selection guidance shown in the connection dialog: ECA with PKCE where the client has installed one (preferred); delegated CLI login where the user already uses `sf` against that org and the client permits it; JWT (and, if adopted, client credentials) only for CI or scheduled headless runs with an admin-configured ECA; device flow (if adopted) only where no browser is available.

**Build order (v0.5).** The MVP builds delegated CLI login first, because it needs no client admin action and unblocks every connected feature, then ECA PKCE, the preferred method once a client has installed an ECA. JWT bearer follows in V1 with headless writes; device flow and client credentials are evaluated in V1.

| Method | ID | Interactive? | Where the secret lives | Release |
|---|---|---|---|---|
| Delegated Salesforce CLI login | CON-08 | Yes (user already signed in to `sf`) | Nowhere in DataLoader++; access token in memory only | MVP, built first |
| Browser PKCE with an ECA (or approved Connected App) | CON-01 | Yes | Refresh token in OS keyring | MVP, built second |
| JWT bearer | CON-09 | No | Private key in OS keyring or CI secret store | V1 |
| Device flow | CON-11 | Yes, approved on another device | Refresh token in OS keyring | Evaluate for V1 |
| Client credentials | CON-12 | No | Consumer secret in OS keyring or CI secret store | Evaluate for V1 |
| Username-password (OAuth or SOAP) | CON-13 | — | — | Not supported |

```mermaid
flowchart TD
    A[Connection profile on a leaf] --> B{auth_method}
    B -->|eca_pkce / connected_app_pkce| P["System browser PKCE, refresh token in OS keyring"]
    B -->|sf_cli_delegated| C["Invoke sf CLI, access token in memory only"]
    B -->|jwt_bearer| J[Sign assertion with key from keyring or CI secret]
    B -->|device_flow, if adopted| D["Show code, user approves on another device, refresh token in keyring"]
    B -->|client_credentials, if adopted| K["Consumer secret from keyring or CI secret, runs as run-as user"]
    P --> V[CON-04 verify org ID, user, type, API version]
    C --> V
    J --> V
    D --> V
    K --> V
    V --> M{Matches leaf binding?}
    M -->|No| X["Block: identity mismatch"]
    M -->|Yes| S[Immutable connection context for the operation]
```

### 9.2 Object explorer and schema service

Fetch REST global and object describe; show field API names, labels, data types, length/precision/scale, createability/updateability, nillability, defaults, external ID and uniqueness attributes, reference targets, relationships, picklist values and available sensitivity metadata. Enrich with UI API object info and record-type/dependent picklists where supported [S7]. UI rules and page-layout requiredness are not necessarily enforced by data APIs [S8]; label these as business-policy checks, distinct from server constraints. Display unknown permissions or unavailable metadata explicitly.

SOQL workbench: read-only query editor, field/object autocomplete, safe parameter rendering for generated queries, query preview, pagination and streaming export. Support `query` and `queryAll` with explicit deleted/archived-record semantics; show selected fields, filter, expected scope, org and API. Reject non-query operations in the query UI; do not execute arbitrary Apex. Export selection, count, source query and artifact hash in a restricted manifest. Avoid unrestricted full-org exports by default. The editor, grid and export components are shared with the local SQL console (§6.1) from V1.

### 9.3 API portfolio and selection (research-backed decision)

**Decision: REST-first, not SOAP-first.** The execution layer is a capability-aware API router, rather than a thin wrapper over one loader API. Salesforce recommends synchronous batched operations for smaller datasets and Bulk API 2.0 for large jobs (roughly over 2,000 records, a guideline rather than a fixed limit) [S1, S2]. Composite Graph is the major differentiator for connected test-data loading; GraphQL is a separate interface for exploration. Neither replaces bulk ingestion.

Priorities in this section: P0 = core connected/loader release; P1 = differentiated extension, with Composite Graph targeted for V1 if the graph pilot passes; P2 = later/compatibility; Future = outside V1.

| API / resource | Purpose in DataLoader++ | Priority | Constraints / design notes |
|---|---|---|---|
| REST sObject Rows, Describe, Query/QueryAll, Limits | Single-record changes, previews, schema and org capability discovery | P0 | Respect permissions, pagination, response size; single-record unit of work |
| REST sObject Collections | Small flat batches, insert/update/upsert/delete | P0 | Up to 200 records per supported write request; upsert uses one object type and external-ID field; explicit `allOrNone` [S5] |
| REST Composite | Related operations using reference IDs; small transactional units | P0 | Up to 25 subrequests; at most 5 query/queryAll/collections subrequests; nested transaction semantics require tests [S4] |
| Bulk API 2.0 ingest + query | Large CSV jobs, export, insert/update/upsert/soft delete | P0 | Asynchronous; parallel server processing; partition by payload bytes and object limits; not globally atomic [S2, S6] |
| UI API | Record types, dependent picklists and user-aware object information | P0 | Object coverage differs from REST; use as schema enrichment, not bulk transport [S7] |
| REST Composite Graph | Parent-child transactional loading, graph preview, test-data bundles | P1 (V1 target) | Up to 500 nodes total per payload; up to 75 graphs; max depth 15; max 15 distinct endpoint/method/object/version combinations; graph-level rollback; supported sObject endpoints only [S3] |
| Bulk API 1.0 | Explicit serial processing for lock-heavy jobs; compatibility for special supported operations | P1 | Client-managed batches; separate adapter and result mapping; Bulk 2.0 has no serial-mode setting [S6] |
| GraphQL API | Selective multi-object exploration, nested preview, supported aggregates; optional controlled mutations | P1 read / P2 write | UI API object coverage, query/relationship limitations and versioned schema; mutations GA v66.0+, not bulk writes [S9] |
| sObject Tree | Insert-only nested parent-child trees | P2 | Useful if a simpler tree workload justifies dedicated support; up to 200 records per request; do not confuse with graph [S5] |
| REST Composite Batch | Independent heterogeneous requests | P2 | No transaction-wide rollback; not default for data migrations |
| SOAP Partner API | Compatibility with verified legacy requirements | P2 | Do not implement solely for parity; use session/OAuth safely; assess specific header/operation needs and WSDL maintenance |
| Metadata API / Tooling API (read-only) | Retrieve supported schema details, validation-rule and automation inventory, deployment diagnostics | P2 | Additional permissions and complex metadata semantics; not a record loader; no automatic rule disabling or metadata deployment |
| Salesforce Files via REST / ContentVersion | Masked or synthetic attachment transfer | P2 | Separate binary scanning, multipart, access and retention design; unsupported in V1 privacy transfers |
| Pub/Sub API + Change Data Capture | Future incremental replication / change feeds | Future | Event durability typically 72 hours; persist replay/checkpoints, handle gaps with full reconciliation [S11]; no always-on service in V1 |
| Connect REST, Analytics, Data Cloud APIs, industry-specific APIs | Specialized workflows | Future / plugins | Only with validated use case and separate permissions/entitlements; not core CRM CRUD |

Do not implement every API simply because it exists. REST/Collections/Composite/Bulk 2.0 cover the core. UI API improves validation, Composite Graph improves related-data loads, Bulk 1.0 solves a real locking constraint and GraphQL improves exploration. SOAP is optional. Hard delete remains out of initial public scope even if the adapter supports it.

```mermaid
flowchart TD
    A[Validated operation plan] --> B{Read or write?}
    B -->|Read| C{Purpose and volume}
    C -->|Metadata and picklists| UI[REST Describe plus UI API]
    C -->|Large extract| BQ[Bulk 2.0 Query]
    C -->|Interactive relationship exploration| GQL[GraphQL if supported]
    C -->|Ordinary SOQL or preview| RQ[REST Query]
    B -->|Write| D{Dependent records with atomic unit?}
    D -->|Yes| E{Fits Composite limits?}
    E -->|Yes| CO[Composite]
    E -->|No| F{Fits Graph limits and supported?}
    F -->|Yes| GR[Composite Graph]
    F -->|No| STOP[Block or redesign transaction scope]
    D -->|No| H{Lock-heavy and serial required?}
    H -->|Yes| V1[Bulk 1.0 serial or controlled synchronous batches]
    H -->|No| I{Large independent dataset?}
    I -->|Yes| V2[Bulk 2.0 ingest]
    I -->|No| J{One record?}
    J -->|Yes| ROW[REST sObject Rows]
    J -->|No| COL[sObject Collections]
```

Router inputs: operation, selected objects, record count estimate and byte size, dependency DAG, required atomicity, external keys, supported API capabilities, API limits, expected locking, retry safety, connection restrictions and explicit override. The UI must explain the chosen API, expected calls/jobs, transaction boundary and trade-offs. A user override is accepted only if compatible with operation, policy, version, limits and required atomicity. If a graph is too large, never split an atomic business unit without approval; show alternative staged plan and its partial-commit risks. No silent API switch after ambiguous write outcomes.

### 9.4 Composite Graph — differentiated sandbox seeding

Use a graphical relationship plan to build independent business units, e.g., one synthetic household with members, policies and cases. Convert planned nodes to sObject REST subrequests, use stable local reference IDs to resolve dependent records, and return per-graph/per-node results. The scope of atomicity is one graph, not the entire envelope. Salesforce documents a halt threshold after 14 graph failures are exceeded; remaining graphs may be `PROCESSING_HALTED` [S3]. Classify these separately from failed and committed units.

```mermaid
sequenceDiagram
    actor U as Consultant
    participant P as Graph planner
    participant V as Privacy and validation gate
    participant S as Salesforce Composite Graph
    participant J as Job journal
    U->>P: Select masked household, contacts and cases
    P->>P: Resolve dependencies and graph budget
    P->>V: Freeze graph payload and destination
    V-->>P: Approve or block
    P->>J: Persist graph and node reference mapping
    P->>S: POST composite/graph
    S->>S: Resolve node references within each graph
    S-->>P: Per-graph and per-node outcomes
    P->>J: Record committed, rolled back or halted graphs
    J-->>U: Show results and safe retry units
```

Graph planner must validate acyclic dependencies, operation support, limits, required external keys, graph-specific reference IDs and target permissions. Preflight does not execute remote writes. Cycles requiring multiple phases are not atomic across phases and are deferred until explicit repair design. Graph requests must be compiled from masked artifacts, not assembled from unclassified source data. Never retry individual nodes in a rolled-back graph as though they were independently committed.

### 9.5 GraphQL explorer

Offer an optional generated GraphQL query builder for supported relationship views (e.g., Account with Contacts), field selection and schema introspection. Normalize nested results into explicit tables or a relationship preview; do not flatten one-to-many relations implicitly or miscount records. Respect cursors, query limits and object coverage. Inspect GraphQL `errors` even on HTTP 200 and represent partial data. For v66.0+ mutations, add a separate feature flag only after version/capability and transaction tests; child relationship creation and other limitations mean GraphQL must not replace Composite Graph [S9]. No unrestricted query history containing raw sensitive literals.

### 9.6 Connector interface and API contracts

```mermaid
classDiagram
    class SalesforceAdapter {
      <<interface>>
      +capabilities(context) CapabilitySet
      +validate(plan) ValidationResult
      +submit(plan, artifact) JobHandle
      +poll(handle) JobStatus
      +collect(handle) ResultManifest
      +cancel(handle) CancelResult
    }
    SalesforceAdapter <|.. RestAdapter
    SalesforceAdapter <|.. CompositeAdapter
    SalesforceAdapter <|.. GraphAdapter
    SalesforceAdapter <|.. BulkV2Adapter
    SalesforceAdapter <|.. BulkV1Adapter
    SalesforceAdapter <|.. GraphQLAdapter
    class ApiRouter {
      +recommend(plan, capabilities) RoutingDecision
    }
    ApiRouter --> SalesforceAdapter
```

Keep read/schema clients separate from write adapters internally; synchronous adapters can return immediately terminal handles. Normalize results to lineage key, graph/unit ID, remote ID when available, operation, outcome, structured errors, retry eligibility and remote correlation ID. Preserve raw API results only in restricted storage. Define API-specific serializers (null semantics, external ID path encoding, CSV escaping, reference syntax, dates, precision). HTTP success alone is never proof of record success. Use HTTPX or equivalent direct HTTP clients for endpoints not covered by a reviewed SDK; optional `simple-salesforce` wrapper for proven calls. No dependency on Java Data Loader runtime.

## 10. Mapping and preflight

| ID | Requirement | Priority |
|---|---|---|
| VAL-01 | Map source columns to writable target fields; suggest by exact API name, label, aliases and type-aware similarity | P0 |
| VAL-02 | Differentiate insert/update/upsert/delete/read semantics, required values, defaults, explicit clear intent and external IDs | P0 |
| VAL-03 | Validate length, precision, dates, Boolean values, restricted picklists and available record-type rules | P0 |
| VAL-04 | Validate lookup references against destination using bounded set-based queries; resolve by configured target external keys | P0 |
| VAL-05 | Detect duplicate input keys and ambiguous target external IDs; do not guess matches | P0 |
| VAL-06 | Warn on field-level access, unknown metadata, relationship or unsupported object/operation | P0 |
| VAL-07 | Preview proposed changes and produce row/field rule diagnostics, readiness counts and clean export | P0 |
| VAL-08 | Optional read-only inventory of validation rules, flows, triggers and duplicate rules; warn about runtime effects | P2 |
| VAL-09 | Import an existing Data Loader `.sdl` mapping: one `source=destination` pair per line, constants in double quotes, one constant to several comma-separated fields, backslash-escaped spaces; import files have the source on the left, export files the reverse [S24]. Unparseable lines, unknown fields and constants on unsupported operations are reported, never guessed. The imported mapping is validated like any other and never executed directly. | P0 (M3) |
| VAL-10 | Import an Excel mapping sheet using a documented template (Source Column, Target Object, Target Field, Transform, Constant, Lookup/Translation Key, Notes); a sheet with different headers is mapped once by the user and the header mapping saved. Formulas are read as values only; macros are never run. Same validation and reporting as VAL-09. | P0 (M3) |

Field mapping approval persists source/target fingerprints and operation. Read-only and formula fields are suggested for exclusion, not silently removed. Preserve source column provenance. A mapping can use constants, field transforms and approved lookup tables. Never manufacture business-required values automatically. Record readiness states: `PASS_LOCAL`, `WARNING`, `BLOCKED`, `UNKNOWN`; unknown required checks block strict release. Allow explicit exclusion of invalid rows with manifest and audit trail. No universal Salesforce dry-run API is assumed: runtime validation rules, duplicate rules, automation, permissions, record locks and concurrent changes can still cause errors. A test load is a real write and requires separate authorization.

### 10.1 Cross-org reference translation (new in v0.4)

Record IDs differ in every org, including each sandbox of the same production org. Any reference to a configuration or reference record (owners, queues, record types, price books) must be translated by a stable key, not copied. v0.3 already forbids sending source IDs as target lookup IDs (§8.4 step 6, AC-13); this section defines how the translation is built and checked.

| Reference | Default stable key | Notes |
|---|---|---|
| Owner → User | Username, with an optional per-environment username suffix rule; alternatives FederationIdentifier, Email, or an explicit map | Sandbox usernames commonly carry a sandbox suffix (TBC per org); Email is not unique and needs an ambiguity check |
| Owner → Queue | Group with `Type = 'Queue'`, by `DeveloperName` | Owner is polymorphic on queue-enabled objects; detect from describe (`referenceTo` lists more than one type), not a hard-coded list |
| RecordTypeId | `SobjectType` + `DeveloperName` | Never by label; labels are translatable and editable |
| Pricebook2 | Name, or `IsStandard = true` for the standard price book | Explicit map when names differ |
| PricebookEntry | Pricebook key + Product key + `CurrencyIsoCode` (multi-currency orgs) | Missing entry blocks the row |
| Product2 | ProductCode or a configured external ID | ProductCode is not guaranteed unique; ambiguity blocks |
| Other configuration lookups (BusinessHours, Entitlement processes, custom settings records, etc.) | Configured per object: name or external ID | Added through the same translation-table contract, not special code |

| ID | Requirement | Priority |
|---|---|---|
| XREF-01 | A translation table is a versioned workspace artifact per (source environment binding, target environment binding, reference type): source key, source ID (restricted), target ID, match method, status (`matched`, `ambiguous`, `missing`, `inactive`, `overridden`). | P0 (M3 build, M4 apply) |
| XREF-02 | Build the table with bounded, set-based read-only queries against both orgs using the stable key; never by position, label or name similarity. | P0 |
| XREF-03 | `ambiguous` and `missing` block the affected rows by default. Resolution options are explicit: map to a named target record, map to a configured default owner/queue (recorded in the plan), or exclude the rows. No silent fallback to the running user. | P0 |
| XREF-04 | Inactive target users are flagged. Assigning records to inactive owners requires the org setting and the "Update Records with Inactive Owners" user permission [S17]; preflight reports whether the pinned profile appears to have it (TBC how to detect reliably) and blocks otherwise. | P0 |
| XREF-05 | The translation table version is bound into the execution plan hash; a target rebind (ENV-12) or metadata refresh invalidates it. | P0 |
| XREF-06 | File-only workflows (no source org) may load a translation table from CSV/XLSX keyed by the same stable keys; it is validated against the target before use. | P1 |
| XREF-07 *(beyond review, B1)* | Where the target relationship supports it and the parent key is indexed and unique, the serializer may emit Salesforce's native relationship syntax instead of a looked-up ID: Bulk CSV header `Relationship__r.ExternalId__c`, and for polymorphic fields `ObjectType:RelationshipName.IndexedField` (object API name from API v57.0) [S18]. Preflight still checks the parent exists so failures are found before submission. REST/Collections equivalents use nested relationship objects (TBC per adapter). | P1 |
| XREF-08 *(beyond review, B2)* | Picklist value translation: compare source values with the target's active values per record type; map, block or explicitly accept for unrestricted picklists. Inactive and restricted target values block. | P1 |
| XREF-09 | Translation reports show counts by status and reference type; source IDs appear only in restricted artifacts, never in default reports. | P0 |

## 11. Data loading and reconciliation

### 11.1 Operations

V1: REST/SOQL and Bulk 2.0 query/queryAll, insert, update, upsert, and soft delete (permission-controlled; disabled by default until explicitly enabled). Standalone export clean CSV/Parquet, native Data Loader-compatible mapping export if verified with official loader. No hard delete or unrestricted mass updates. Before any write, show target org/user, object, operation, estimated rows, API, atomicity, privacy status, payload checksum and expected side effects. Destructive operations require explicit typed confirmation and permission; a production write needs the production acknowledgement at approval (INT-148).

### 11.2 Durable job state and cancellation

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Preflighted: validation and policy checks
    Preflighted --> Approved: user confirms immutable plan
    Approved --> Submitting: persist local intent
    Submitting --> Running: remote handle saved
    Submitting --> Unknown: response lost
    Running --> Collecting: terminal remote status
    Running --> CancelRequested: user cancels
    CancelRequested --> Collecting: remote outcome known
    CancelRequested --> Unknown: remote outcome uncertain
    Unknown --> Collecting: reconcile remote state
    Collecting --> Succeeded: all expected committed
    Collecting --> Partial: some committed
    Collecting --> Failed: no confirmed success and terminal failure
    Collecting --> Unknown: missing or ambiguous evidence
    Partial --> Draft: create new retry plan
    Failed --> Draft: approved retry when safe
    Succeeded --> [*]
```

Bulk 2.0: create job, persist remote ID, upload approved CSV, mark UploadComplete, poll, collect successful/failed/unprocessed results and reconcile. Query jobs: download all pages before marking complete; track locator/checkpoint and manifest. Set bounded polling, timeouts, backoff/jitter and honor rate-limit guidance. Enforce payload byte and job limits from current docs and supported version; use conservative configurable partitions. Salesforce cleans terminal bulk jobs after the documented retention period (see [S2]); collect results promptly. Closing the app must not imply a server job is canceled. Persist status and resume monitoring when reopened. No promises of exactly-once execution; an ambiguous submission is not automatically retried.

### 11.3 Result lineage and error workbench

Persist remote job IDs and per-unit correlation keys; match results using stable input identifiers supported by the operation, not assumed response order or a fabricated extra Salesforce field. For indistinguishable rows where reliable mapping is unavailable, report ambiguity and block automatic retries. Reconcile mutually exclusive outcomes: committed, failed, rolled back, unprocessed, excluded, unknown; every planned lineage unit must be accounted for. Group errors by object, field and code (e.g., `REQUIRED_FIELD_MISSING`, `INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST`, `UNABLE_TO_LOCK_ROW`). Preview corrections, make a new recipe version and regenerate a retry artifact. Re-run privacy gate for any changed bytes; retry only confirmed safe units. Prefer verified unique external IDs for replayable upsert; account for automation side effects even on upsert. Never blindly replay inserts or ambiguous timeouts.

### 11.4 Recovery and verification

Optional approved pre-update snapshot captures only required fields, with restricted storage and explicit retention. A compensating plan is not a transaction rollback; automation, deletes, cascades and later edits may make reversal unsafe or impossible. Show conflicts and require approval. Verify record counts, mapped keys, selected transformed attributes, orphan references and representative business invariants. Reports contain redacted totals, policy/schema/plan hashes, remote job references subject to policy, and unresolved outcomes. Full raw success/error CSVs are sensitive and never included in ordinary support bundles.

### 11.5 Load settings — Data Loader parity (new in v0.4)

Settings people expect from Data Loader, expressed per execution plan (not as global preferences), so that a plan's hash captures exactly how it will run. Where an API has no equivalent of a setting, the UI says so and the router takes it into account; no setting is silently ignored.

| ID | Setting and requirement | API behavior (verified) | Priority |
|---|---|---|---|
| LDS-01 | **Assignment rules**: none, active rule, or a named rule. Always sent explicitly *(B3)*. | REST `Sforce-Auto-Assign`: `TRUE`, `FALSE` or an AssignmentRule ID; applies to Account, Case and Lead creates/updates; **defaults to TRUE when omitted** [S19]. Bulk API 2.0 job property `assignmentRuleId` for Case and Lead, API v49.0+ [S20]. Bulk 2.0 has no documented "off" value beyond omitting it, and no Account support (TBC). | P0 (M4) |
| LDS-02 | **Duplicate rules**: allow save on alert, include record details, run as current user. | REST `Sforce-Duplicate-Rule-Header: allowSave=…; includeRecordDetails=…; runAsCurrentUser=…`, API v52.0+, applies to create, update, upsert [S21]. The Bulk 2.0 job definition documents no duplicate-rule option [S20]; whether and how duplicate rules run under Bulk is TBC in the M4 spike. Until confirmed, the router warns when a plan needs duplicate-rule control on Bulk. | P0 (M4) |
| LDS-03 | **Insert nulls / clear fields**: off by default. When on, only fields the mapping marks as "clear intent" are cleared; blanks elsewhere stay "no change". | Bulk 2.0 CSV: `#N/A` sets null; an empty value does not clear on update [S22]. REST JSON: explicit `null`. Serializer owns this per §5.2 and §9.6. | P0 |
| LDS-04 | **Date and time**: source time zone per mapping (IANA name, default the source system's declared zone, never the laptop's silently); day-first vs month-first parsing for ambiguous dates; preview of converted values; ambiguous or non-existent local times (DST) are flagged. | dateTime serialized as `yyyy-MM-ddTHH:mm:ss.SSS+/-HH:mm` or `…Z`; date as `yyyy-MM-dd`, no offset [S23]. Exports state that dateTime values are UTC. | P0 |
| LDS-05 | **Batch and partition size** per adapter, bounded by documented limits, with conservative defaults. | Collections up to 200 records per request [S5]; Bulk API 1.0 client batches up to 10,000 records [S2]; Bulk 2.0 has no client batch size, the server splits every 10,000 records into a batch [S26]; per-job upload 150 MB, recommended ≤100 MB raw to allow for base64 [S2]. DataLoader++ exposes "records/bytes per job" for Bulk 2.0 instead of a batch size. | P0 |
| LDS-06 | **Set Audit Fields**: allow mapping CreatedDate, CreatedById, LastModifiedDate, LastModifiedById on create only. Off by default; requires a per-plan toggle, a target that is not production unless the per-plan toggle is set again for production with the production acknowledgement (INT-148), and typed confirmation. | Requires the org-level UI setting and the "Set Audit Fields upon Record Creation" user permission; `SystemModstamp` cannot be set [S17]. Preflight checks whether the fields are createable for the pinned user via describe (TBC that describe reflects the permission; verify in M3 spike). User references in audit fields go through §10.1 translation. | P1 (M4) |
| LDS-07 | **Serial processing** for lock-heavy loads. | Bulk 2.0 has no serial mode; use Bulk 1.0 serial or controlled synchronous batches [S6] (already in §9.3). | P1 |
| LDS-08 | **CSV options** for Bulk: column delimiter and line ending. | Bulk 2.0 job properties `columnDelimiter` and `lineEnding` [S20]. | P0 |
| LDS-09 | **Settings import**: read the relevant subset of a Data Loader configuration where present (batch size, Bulk/serial flags, insert nulls, time zone, date format) and propose equivalent plan settings for review. | Data Loader config keys are TBC against the current Data Loader repository; import is advisory only. | P2 |
| LDS-10 *(B4)* | **No silent truncation**: values longer than the target length block. Truncation only through an explicit recipe step that reports affected rows. | — | P0 |

Every plan's approval screen lists the effective settings in plain words ("Assignment rules: off", "Nulls: 3 fields will be cleared", "Time zone: America/New_York → UTC"). Settings are part of the plan hash; changing any setting creates a new plan version.

### 11.6 API budget preflight (new in v0.4)

| ID | Requirement | Priority |
|---|---|---|
| BUD-01 | Before approval, read the target's `/limits` resource: `DailyApiRequests`, `DailyBulkApiBatches` (Bulk API and Bulk 2.0 ingest batches), `DailyBulkV2QueryJobs`, `DailyBulkV2QueryFileStorageMB`, each with maximum and remaining [S25]. | P0 (M4) |
| BUD-02 | Estimate the plan's consumption per adapter: REST and Collections calls (records ÷ 200 plus describe, lookup, polling and result calls); Bulk 2.0 batches (one per 10,000 records per job [S26]); Bulk 2.0 query jobs and result storage; Composite and Graph requests. Show the estimate beside remaining allocation. | P0 |
| BUD-03 | Account for documented ceilings: 15,000 Bulk batches per rolling 24 hours shared by Bulk API and Bulk 2.0 [S2]; 150,000,000 Bulk 2.0 ingest records per day, beyond which remaining data is not processed and the job fails [S26]; 10,000 Bulk 2.0 query jobs per 24 hours [S2]. | P0 |
| BUD-04 | Configurable headroom (default: warn below 20% remaining after the plan, block below 5%; both per client policy). Other integrations share the org's allocation, so the estimate is a planning aid, not a guarantee. | P0 |
| BUD-05 | Re-read `/limits` at submit; values can lag by up to five minutes [S25]. If remaining allocation dropped below the block threshold since approval, stop and ask for a new approval. | P0 |
| BUD-06 | Record estimated vs actual consumption in the job journal to calibrate estimates; no raw values. Bulk results are retrievable for 7 days after completion [S2]; the jobs view warns before that window closes for uncollected results. | P1 |

### 11.7 Load-window checklist (new in v0.4, beyond review B5)

Before a large or multi-object write, show a read-only checklist the user ticks or dismisses with a reason, stored with the plan: automation bypass switches the client owns (custom settings, permission-based bypass) and who turns them on and off; sharing recalculation timing; sandbox email deliverability and outbound integrations suppressed (§8.3); integration or migration user in place; record locking risks on parents with many children. DataLoader++ never changes these settings itself (§13 "no automatic automation disabling"); the checklist only reminds and records. Priority P1 (M5).

### 11.8 Load Advisor (new in v0.5)

People often start with a question rather than a mapping: "I have 200 accounts and 500 contacts, what should I do?" The Load Advisor answers it from the same engines that will run the load: the API router's `recommend()` (§9.3), preflight and validation checks (§10), translation status (§10.1), load settings (§11.5) and the API budget estimate (§11.6). It adds no new rules of its own about Salesforce; it orders, explains and cites what those engines already decide. It is the same service in the UI, in Quick Load's Check step (QL-08) and in the CLI (`dlpp advise`).

```mermaid
flowchart LR
    S["Scenario: objects, counts or files, operation, target (optional)"] --> A[Load Advisor service]
    A --> R["ApiRouter.recommend()"]
    A --> P[Preflight and validation checks]
    A --> X[Translation table status]
    A --> B[API budget estimate]
    R --> F[Findings, each with source check ID]
    P --> F
    X --> F
    B --> F
    F --> O["Plain answer: order, linking, API choice, blockers, cost"]
    F -. V2 opt-in, findings and schema only .-> L[LLM follow-up layer]
    O --> D["Create draft plan (all gates still apply)"]
```

| ID | Requirement | Priority |
|---|---|---|
| ADV-01 | **Scenario input.** Objects with record counts typed by the user, or taken from imported files and a draft mapping; operation per object; optional target environment leaf. Counts may be estimates; the answer says which counts were typed and which were measured. | P0 (MVP) |
| ADV-02 | **Load order.** Parents before children, from describe relationships (connected) or a declared relationship list (offline). Self-lookups and cycles are reported as needing two passes, never silently ordered. | P0 (MVP) |
| ADV-03 | **Parent linking.** Recommends linking children to parents by a target external ID, names the external ID field that exists, or says that none exists and what that means (query-then-rewrite, or create one). Uses native relationship syntax only if XREF-07 (B1) is kept. Never recommends copying source record IDs. | P0 (MVP) |
| ADV-04 | **API choice and why.** Per object: REST Collections, Bulk 2.0 or (V1) Composite / Composite Graph, from `ApiRouter.recommend()`, with the threshold that decided it (DEC-10, starting at Salesforce's ~2,000-record guideline [S1, S2]) and the trade-off in one line (for example "Bulk 2.0: asynchronous, not atomic, 1 batch per 10,000 records"). | P0 (MVP) |
| ADV-05 | **Blocking checks.** Lists what would block or warn, from preflight: missing required fields, orphan children, duplicate input keys, duplicate-rule control on Bulk (LDS-02), record types and restricted picklists, unresolved translations (owners, queues, record types), over-length values. Each says how to clear it. | P0 (MVP) |
| ADV-06 | **API cost against limits.** Estimated calls, Bulk batches and query jobs per object (BUD-02), next to remaining allocation from `/limits` when connected (BUD-01), with the BUD-04 warn and block thresholds. | P0 (MVP) |
| ADV-07 | **Traceable and deterministic.** Every line of advice cites the check, rule or estimate ID and the input that produced it; a line with no source is a defect. Same scenario, metadata snapshot and engine versions give the same advice. | P0 (MVP) |
| ADV-08 | **Offline, file-only mode.** Works without a connection from declared counts, files and an imported schema snapshot. Checks that need the org are listed as "not checked (offline)", never as passed. | P0 (MVP) |
| ADV-09 | **Read-only.** The advisor never writes to Salesforce, never creates, approves or runs a plan, and never changes settings. "Create draft plan from this advice" pre-fills a draft that then goes through mapping, preflight, budget, approval and every other gate unchanged. | P0 (MVP) |
| ADV-10 | **Optional LLM follow-up layer (V2).** Off by default; enabled per client policy, for an approved local or enterprise endpoint only. The model receives advisor findings and schema metadata (object and field API names, types, counts, check IDs) and nothing else: no row values, sample values, file names that could hold client names, or source record IDs. The exact payload is shown before sending. Answers must cite findings; the layer cannot execute, create or change plans, or call tools that do. Any model is subject to the provenance policy (STD-06–08). | V2 |
| ADV-11 | **Export.** The advice exports as redacted Markdown and JSON (with check IDs), for a ticket or a client email; no record values. | P0 (MVP) |

Example (synthetic, connected to a sandbox):

```text
Scenario: insert 200 Account, 500 Contact into Northwind / Sales / UAT (00D...synthetic)
1. Load Account first, then Contact (Contact.AccountId -> Account).          [ADV-02 describe]
2. Link Contact to Account by Account.Legacy_Key__c (external ID, unique).    [ADV-03 describe]
3. Account: REST Collections, 1 request. Contact: REST Collections, 3 requests.
   Both are under the 2,000-record Bulk threshold.                            [ADV-04 router, DEC-10]
4. Blocks: 12 contacts have no matching account key.                          [VAL-04]
   Warns: Contact.LeadSource has 3 values not active in the target.           [VAL-03]
5. Cost: about 10 API calls including describes and lookups;
   112,400 of 115,000 daily calls remain.                                     [BUD-01, BUD-02]
Not checked: duplicate rules run on Collections as configured (LDS-02 header: allowSave=false).
```

## 12. Multi-object sandbox data preparation

### 12.1 V1 workflow and graph strategy

Select a root population (e.g., approved sample of accounts), permitted related objects and bounded traversal criteria. Resolve a declared relationship DAG and identity namespace, extract only approved fields, stage securely, mask consistently, validate target schema and dependencies, create an execution plan, load and reconcile. V1 supports explicit parent-child relationships with stable source keys and target external-key or ID mapping. Auto-discovering all related objects is not a V1 requirement.

```mermaid
flowchart TD
    A[Select authorized source and verified sandbox] --> B[Define population and relationship scope]
    B --> C[Extract minimum necessary fields]
    C --> D[Resolve identities and relationships]
    D --> E[Apply versioned cross-object masking policy]
    E --> F[Validate privacy, uniqueness and schema]
    F --> G{Atomic household-sized unit?}
    G -->|Yes| H[Composite or Composite Graph]
    G -->|No| I[Topological parent-first Bulk or Collections stages]
    H --> J[Reconcile units and target IDs]
    I --> J
    J --> K{All required relationships resolved?}
    K -->|Yes| L[Redacted verification report]
    K -->|No| M[Quarantine unresolved units and review]
```

Plan object order topologically; for high volumes persist target IDs after each parent stage and rewrite child references. Never confuse source IDs, pseudonymous external IDs and target IDs. Handle missing parents with explicit exclude/block policy. Many-to-many junctions, self-lookups, polymorphic references, multi-currency, Person Accounts and owner/record-type mapping require dedicated fixtures and capability flags; unsupported cases block rather than silently corrupt data. A staged migration is not globally atomic. Composite Graph is for bounded transactional units, not mass migration throughput by default.

### 12.2 In-place sandbox masking (V1.x)

Separate mode after a refresh: verify sandbox, approved isolation/outbound controls, extraction of selected fields, masking, update, post-scan and evidence. Production data already exists in the sandbox before this process; do not market it as pre-load protection. No in-place production masking. Consider object-specific dependencies, immutable fields, uniqueness and audit-retention policies. Require explicit client review; existing sandbox masking is not necessary to ship V1.

### 12.3 Root population sampling (new in v0.4)

§12.1 starts with "select a root population"; this section defines how. The goal is a subset that is representative enough to test business processes, closed under the relationships the plan needs, small enough for the target sandbox and API budget, reproducible, and no larger than necessary for privacy.

```mermaid
flowchart TD
    A[Choose root object and selection mode] --> B[Preview counts with read-only COUNT queries]
    B --> C[Apply caps: total, per object, per stratum, bytes]
    C --> D[Upward closure: required parents of selected rows]
    D --> E[Downward expansion: children per parent up to caps]
    E --> F{Within caps and API budget?}
    F -->|No| C
    F -->|Yes| G[Freeze sample manifest: mode, seed, filters, keys, counts]
    G --> H[Extract minimum necessary fields]
```

| ID | Requirement | Priority |
|---|---|---|
| SMP-01 | Selection modes for the root object: explicit key list (file or pasted), SOQL filter built in the query workbench (read-only), seeded random sample, and time window. | P0 (M5) |
| SMP-02 | Stratified sampling: choose one or more stratum fields (e.g., record type, status, region), set per-stratum quota or proportional allocation and a minimum per stratum so rare but important cases are present. | P1 |
| SMP-03 | Relationship closure: required parents of every selected record are pulled in (upward closure) so lookups resolve; children are expanded per declared relationship with a per-parent cap and a deterministic order rule (e.g., most recent N). Missing parents follow §12.1's exclude/block policy. | P0 |
| SMP-04 | Size caps: total records, per object, per stratum, estimated bytes, and target sandbox storage where known (`DataStorageMB` from `/limits` [S25]). Caps are hard limits; the preview shows which cap binds. | P0 |
| SMP-05 | Reproducibility: random and stratified modes use a recorded seed over a canonical ordering of stable source keys; the frozen sample manifest records mode, seed, filters, caps, closures, keys (restricted) and counts. The same manifest against the same source state gives the same sample. | P0 |
| SMP-06 | Preview before extraction: counts per object and stratum from read-only aggregate queries, plus API budget estimate (§11.6). No record values are extracted until the manifest is approved. | P0 |
| SMP-07 | Privacy check on the sample: warn when a stratum or combination of quasi-identifiers yields very small groups that make individuals easier to single out; offer merging strata or generalization (§8.2). | P1 |
| SMP-08 | Exclusion lists: keys or filters that must never be sampled (e.g., VIP, legal hold, opted-out records), applied before sampling and recorded in the manifest. | P0 |
| SMP-09 | Partial Copy sandbox templates are a Salesforce-side alternative for some cases; DataLoader++ sampling does not depend on them and does not claim equivalence. | — |

## 13. Security, privacy and compliance

| Control | Mandatory behavior |
|---|---|
| Threat model | Consider malicious workspace files, compromised endpoint, confused target org, token leakage, insider access, raw results, temp/spill files, unsafe retries and dependency supply chain; from v0.6 also local SQL console misuse, notebook export and preferences or recents revealing client names (§13.2) |
| Network | TLS validation on; only approved Salesforce and authentication destinations by default; no telemetry, analytics or remote AI unless separately enabled |
| Storage | One store per kind of state (§5.4): `preferences.toml` (no client data), `registry.sqlite` and per-workspace `state.sqlite` (no record values), one DuckDB database per workspace, OS keyring for secrets. Restrict permissions; require encryption at rest for strict regulated mode per §13.1 (ENC-01–06); include DuckDB spill, console snapshots, caches, swap, crash dumps, artifacts, logs and backup locations in deployment threat model |
| Secrets | OS keyring or client-approved secret backend; never in SQLite, DuckDB or the preferences file; never plaintext fallback; key rotation, revocation, namespace isolation; encryption keys separate from data |
| Logging | Structured redacted logs by default; no payloads, SOQL literals, auth headers, raw identifiers or plaintext exception bodies; sanitize remote error strings |
| Data lifecycle | Explicit retention per raw/derived/results/mapping artifact; cleanup on cancellation, logout and startup recovery; cannot guarantee physical erasure on SSDs, snapshots or backups |
| UI | Mask sensitive previews by default in strict mode; explicit authorized reveal where policy allows; protect clipboard and export actions; screen capture remains an OS risk |
| Supply chain | Lock dependencies, SBOM, vulnerability scanning, signed releases, dependency/license notices; no arbitrary plugin execution in V1 |
| Policy governance | Versioned policy and reviewer evidence, optional organizational signatures later; distinguish local user approval from independent compliance approval |
| Client isolation | Client-scoped repositories, artifact roots, keyring namespaces, cache keys and job queries; no cross-client direct transfer; local grouping is not a substitute for OS-level isolation or enterprise RBAC |
| Target safety | Verify sandbox at submit, enforce masked approved bytes, no raw fallback, no automatic automation disabling, require independent outbound suppression |

HIPAA Safe Harbor and Expert Determination are distinct paths; a general masking recipe, HMAC token or date shift alone does not establish either [S12]. Other regulations and contractual controls require client-specific legal/security review. DataLoader++ is a technical aid, not a certification authority. A local-first design still transmits data to the selected Salesforce endpoint. Raw data may not be permitted on a user workstation at all; use an approved VDI or managed execution host where required. SQLite audit state is not a tamper-proof regulated audit system. Exports are review evidence, not regulatory attestation.

### 13.1 Encryption at rest (new in v0.4; decision DEC-04 for Venkat)

v0.3 said "approved encrypted storage" without naming a mechanism. The options below were checked against current documentation; the recommendation is a proposal, not a decision.

| Option | What it protects | Strengths | Limits |
|---|---|---|---|
| A. DuckDB encrypted database files | Working tables, joins, staging; WAL and temp/spill files when an encrypted database is attached | Built in since DuckDB 1.4: AES-GCM-256 (default, authenticated) or AES-CTR-256; `ATTACH … (ENCRYPTION_KEY …)`; WAL encrypted; temp files encrypted automatically for encrypted databases [S27] | Not yet NIST-validated [S27]; key management is ours; temp files after a crash are unreadable leftovers that need cleanup [S27] |
| B. Parquet modular encryption | Managed and exported Parquet artifacts, per column | DuckDB reads and writes encrypted Parquet [S27, S28]; per-column keys allow encrypting only sensitive columns | Polars' native Parquet reader does not appear to support modular encryption (TBC); encrypted artifacts would be read through DuckDB, which affects the "one primary representation per stage" rule (§4.2) |
| C. OS volume encryption | Everything on disk, including swap, crash dumps, logs and caches the app cannot control | BitLocker / FileVault are standard on managed laptops; covers what A and B cannot | Protects against lost devices, not against other processes of the signed-in user; the app can detect but not enforce it |
| D. SQLCipher for `registry.sqlite` and `state.sqlite` | Registry, workspace metadata and job journal | Mature, transparent SQLite encryption | Extra native dependency in both installers; unnecessary if the SQLite stores hold no sensitive values (which §5.1 and §5.4 already require) |
| E. App-level AES-GCM envelope (`cryptography`) for opaque artifacts | Raw imports, result CSVs, snapshots | Simple, auditable, uses a standard library already in the stack | Files must be decrypted to a temp location or streamed for processing; more code to own |

**Recommendation:** layer C + A + B, with E for non-tabular artifacts, and no SQLCipher.

| ID | Requirement | Priority |
|---|---|---|
| ENC-01 | Strict regulated mode checks that the workspace and artifact roots sit on an OS-encrypted volume (BitLocker on Windows, FileVault on macOS) and blocks if it cannot confirm it; standard mode warns. Detection method per OS is TBC in M0. | P0 |
| ENC-02 | Restricted and approved tabular data at rest lives in DuckDB databases attached with AES-GCM-256 and one data-encryption key per client and workspace; temp-file encryption is on. Startup recovery removes orphaned encrypted temp files. | P0 (V1) |
| ENC-03 | Managed Parquet artifacts classified `RAW_RESTRICTED`, `DERIVED_RESTRICTED` or `MASKED_UNVERIFIED` use Parquet modular encryption; `MASKED_APPROVED` exports follow the client policy. | P1 |
| ENC-04 | Non-tabular restricted artifacts (raw imports, result CSVs, snapshots) use AES-GCM envelope encryption via `cryptography`. | P0 (V1) |
| ENC-05 | Data-encryption keys are generated per client/workspace, wrapped by a key-encryption key held in the OS keyring (or client-approved provider), separate from masking HMAC keys (§8.4). Rotation re-encrypts by copy (DuckDB `COPY FROM DATABASE` [S27]); losing the key means losing the data, and the UI says so. | P0 (V1) |
| ENC-06 | `registry.sqlite` and every workspace `state.sqlite` stay plain SQLite and are tested to contain no record values, secrets or keys (AC-17, AC-38); `preferences.toml` follows STO-03. Revisit SQLCipher only if that rule has to change. | P0 |

Data in memory (Polars frames, Qt models) and anything the OS swaps is outside A, B and E; option C is the only cover for swap and crash dumps, which is why ENC-01 is a gate in strict mode.

### 13.2 Threats added in v0.6

| Threat | Control | Test |
|---|---|---|
| SQL console reads files, the network or another database (including another client's) | Engine lock-down: external access off, file system disabled, extensions off, configuration locked; console views only (SQL-03, SQL-04) | AC-37 |
| SQL console changes data | Statement allowlist plus an engine opened read-only over a snapshot (SQL-02, §6.1.2) | AC-37 |
| Raw values revealed in the console beyond policy | Console never shows more than the Data Explorer; strict mode shows masked artifacts only (SQL-05) | AC-37 |
| Literals (record values) in logs, audit, history or saved queries | Fingerprints only in audit; in-memory history; saving warns; bundles exclude saved queries unless picked (SQL-07, SQL-08) | AC-37, AC-17 |
| Runaway query exhausts memory or disk | Limits, timeout and a child process the app can stop (SQL-06) | AC-37 |
| Results or notebooks leave without export controls | Results and notebooks are exports with manifest, classification and audit; strict mode exports masked only; no notebook export where encrypted exports are required (SQL-09, NBK-02, NBK-03) | AC-37 |
| Preferences or recents reveal client names | Allowlisted preference keys only; recents client-scoped in `registry.sqlite`; UUID folder names (STO-03, STO-08, STO-09) | AC-38, AC-22 |

## 14. Non-functional requirements

Provisional engineering targets, to be validated on Windows and macOS baseline (8 logical CPU cores, 16 GB RAM, SSD; synthetic data only). Publish exact test setup, dataset width and distribution; no performance claim until measured.

| NFR | Target / test |
|---|---|
| Responsiveness | Grid first page within 3 seconds for indexed/cached 100k-row dataset; long tasks off UI thread; visible progress and cancel |
| Dataset scale | Profile 1M rows x 30 mixed-type columns; peak process-tree RAM target <= 4 GB under configured spill; 2 GB CSV stress case without out-of-memory on baseline |
| Processing correctness | Row and lineage counts exact; bounded approximate statistics explicitly labeled; no approximate validation of strict constraints |
| Reproducibility | Same input, policy, mapping and pinned engine versions produce same canonical output in declared scope; hash excludes nonsemantic runtime timestamps |
| Reliability | Recover local workspace and known remote jobs after forced termination; no automatic duplicate writes |
| Accessibility | Keyboard navigation, focus states, accessible labels, color-independent status, dark/light themes, HiDPI support |
| Compatibility | Test supported macOS Apple Silicon and Windows x64; evaluate Intel Mac/Windows ARM demand separately; pin documented Python and dependency versions |
| Usability | New admin can import, identify issue, approve fix, validate and export without writing Python |
| Security | No plaintext secrets in workspace/logs; strict-mode tests for every outbound path; no network during offline preparation except explicitly requested approved features |

## 15. Implementation structure and stack

```text
dataloaderpp/
  pyproject.toml
  src/dataloaderpp/
    core/                 # contracts, typed errors, policy, lineage
    engines/
      profiling/          # Polars, streaming statistics
      transform/          # declarative operations, recipes
      privacy/            # detection, strategies, identity vault, gate
      mapping/            # suggestions and approved mappings
      validation/         # operation-aware checks
      reconciliation/     # normalized job and record outcomes
    application/          # commands, workflows, routing, orchestration
      environments/       # registry commands, scope checks, binding lifecycle
      advisor/            # Load Advisor (§11.8): read-only, composes router, preflight, budget
      query/              # read-only SQL console service and console views (§6.1, V1)
    connectors/salesforce/
      auth/               # OAuth and connection profiles
      schema/             # Describe, UI API, cache
      adapters/           # REST, Collections, Composite, BulkV2, Graph, etc.
      serialization/      # versioned API-specific data semantics
    infrastructure/       # keyring, workspace, SQLite stores, DuckDB, artifact store (§5.4)
      registry/           # registry.sqlite: client-scoped repository, migrations, binding history, recents
      preferences/        # preferences.toml model, load, atomic save, reset (STO-02–04)
      console_engine/     # locked-down DuckDB child process for the SQL console (§6.1.2, V1)
    ui/                   # PySide6 models, views, workers, accessible widgets
    cli/                  # headless CLI over application services (no PySide6 import)
  tests/{unit,contract,integration,e2e,security,performance}/
  fixtures/synthetic/
  examples/{recipes,policies,mappings}/
  docs/
  packaging/{windows,macos}/
  .github/workflows/
  LICENSE
  NOTICE
```

| Area | Proposed technology and rationale |
|---|---|
| Runtime / environment | Python 3.14 minimum (STD-01); uv with a committed `uv.lock` (STD-02). PySide6 6.10 supported up to Python 3.13, with 3.14 planned for 6.11 [S29]; pin the first PySide6 release with 3.14 wheels on both targets and confirm Polars, DuckDB and keyring wheels in the M0 spike |
| Desktop | PySide6 Qt Widgets, model/view architecture, PyQtGraph or Qt-compatible plotting (license review required) |
| Processing | Polars lazy scans; DuckDB SQL/joins and bounded spilling; Arrow interchange only as needed |
| Import/export | Polars CSV/Parquet; OpenPyXL read-only Excel or compatible tested reader; preserve lexical IDs; no macro execution |
| Configuration | Pydantic v2 versioned models, JSON/YAML safe parsing, JSON Schema export; UI preferences in `preferences.toml`, read with stdlib `tomllib` and written with `tomli-w` (license TBC), located with `platformdirs` (license TBC) (STO-02, ADR-017) |
| Local state | Stdlib `sqlite3` for the app-level `registry.sqlite` and per-workspace `state.sqlite` (no record values, ENC-06); one DuckDB database per workspace, encrypted per §13.1, and managed Parquet artifacts; OS keyring for secrets; OS volume encryption checked in strict mode (§5.4) |
| Local query | DuckDB read-only console in a child process over a snapshot, with external access off and configuration locked [S33]; shares the SOQL workbench UI (§6.1, V1) |
| Privacy | HMAC via standard library, cryptography for envelope encryption, Faker with controlled fixtures, optional Presidio later with an approved spaCy pipeline; any optional NER or embedding model must pass the model provenance policy (STD-06–08); no generative LLM dependency |
| CLI | Typer or argparse per the Python standards; JSON output mode; no PySide6 import (§15.1) |
| Matching | RapidFuzz for suggestions, deterministic joins for identity, NetworkX or simple DAG library for dependency planning |
| HTTP / auth | HTTPX, vetted OAuth client, OS keyring; `simple-salesforce` selectively if contract tests pass |
| Tests | pytest, pytest-qt, QtTest's `QAbstractItemModelTester`, property-based tests (Hypothesis), mock HTTP fixtures, gated scratch/sandbox integration; screenshot comparison tool TBC (§16.1.1); import-linter for layer rules |
| Packaging | PyInstaller on each target OS producing a windowed app and a console `dlpp` from one bundle (CLI-16, TBC), Windows installer via reviewed tool, macOS .app + DMG, GitHub Actions; PySide6 in a `gui` extra so the CLI installs without it |

Do not make the UI a dependency of core engines. Favor small typed interfaces over a plugin framework until real integrations justify it. Do not create a shared monorepo with other projects until actual reuse is demonstrated. Optional AI later may suggest mappings/recipes with structured output, no autonomous execution or unrestricted data access; explicit opt-in and approved local/enterprise endpoints only.

### 15.1 Headless CLI (new in v0.4; moved from V2+ to M1)

The CLI is the second client of the application services, built from M1 so recipes, policies and plans can run in CI and so every service has a non-GUI test harness. From v0.6 it also covers setup, so a user can go from install to an approved run without opening the GUI once (CLI-11–15, AC-39). It grows milestone by milestone with the services it wraps. Working command name `dlpp` (TBC with the product name review).

| ID | Requirement | Priority |
|---|---|---|
| CLI-01 | The CLI calls the same application services and command handlers as the UI. No business rule, gate or check exists only in the CLI or only in the UI; contract tests run the same scenarios through both. | P0 (M1) |
| CLI-02 | Offline commands from M1: import, profile, run a recipe to a new artifact, validate a recipe file, diff two artifacts, export. | P0 (M1) |
| CLI-03 | Privacy commands from M2: scan, check policy coverage, run masking, run the privacy gate and write the redacted gate report. | P0 (M2) |
| CLI-04 | Connected read commands from M3: list environments, verify a profile, pull schema, check a mapping, build a translation table, estimate API budget, and `advise` (§11.8; offline mode needs no connection). | P0 (M3) |
| CLI-05 | Write commands from M4: create a plan (frozen, hashed), show a plan, and run an approved plan. A run requires an approval record bound to the exact plan hash, created by a human in the UI or with an interactive typed confirmation in the terminal. `--yes`-style flags never approve a write. | P0 (M4) |
| CLI-06 | Unattended runs (CI) may execute only plans whose approval record was created in advance for that plan hash, against an environment whose client policy allows headless writes, never production by default, and only with a JWT or delegated profile bound to that leaf. Any change to artifact, mapping, settings, translation table or binding invalidates the approval. | P1 (M4) |
| CLI-07 | Machine-readable output (`--json`) and documented exit codes: 0 success, distinct codes for validation blocked, privacy gate blocked, identity mismatch, budget blocked, partial, unknown outcome. | P0 |
| CLI-08 | Same logging and redaction rules as the UI; no secrets, tokens or record values on stdout, stderr or in arguments. Secrets are never accepted as command-line arguments. | P0 |
| CLI-09 | Recipes, policies and mapping files are data, not code; the CLI never executes shell commands or Python from them (§5.3). | P0 |
| CLI-10 | `dlpp sql` (new in v0.6) runs a read-only query against a workspace's console views under SQL-02 to SQL-09. The query comes from a file or stdin, never as a command-line argument (CLI-08). Results go to a restricted artifact; stdout shows only column names, row count, artifact ID and query fingerprint, with `--json` per CLI-07. | P0 (V1, with SQL-01) |
| CLI-11 | `dlpp client` with `create`, `list`, `show`, `rename` and `archive` (new in v0.6) over the same registry service as the UI (ENV-01, ENV-10). Archive asks for typed confirmation in a terminal and never cascades to artifacts or jobs. | P0 (0.2.0) |
| CLI-12 | `dlpp env` with `create`, `list`, `show` and `archive` (new in v0.6) for org families and environments under a client: expected type and access policy, one production leaf per family enforced (ENV-02). `list` shows connection state, verified org ID and production or read-only marking in text (ENV-06); output never includes a token or secret reference value. | P0 (0.2.0; `verify` with CLI-14) |
| CLI-13 | `dlpp workspace` with `create`, `list`, `show`, `archive` and `assign` (new in v0.6): create assigned to a client or unassigned offline; `list` is client-scoped; `assign` is the explicit assignment ENV-09 requires before connected use; `--path` chooses a location with the STO-09 warning. | P0 (0.2.0) |
| CLI-14 | `dlpp login` and `dlpp verify` (new in v0.6) create a connection profile on an environment leaf and verify it. `--method sf-cli --alias <alias>` uses delegated CLI login and works with no display (CON-08). `--method pkce` opens the system browser for ECA PKCE with a loopback redirect and prints the sign-in URL when no browser can be opened (CON-01; terminal-only behavior TBC in the sign-in spike). JWT follows in V1 (CON-09); its private key is read from a file or stdin into the keyring and never echoed. `verify` checks org ID and user against the leaf binding (CON-04); the first binding needs a typed confirmation of the org ID and type shown, as in the UI. No password or security token option exists (CON-13). | P0 (0.3.0; JWT 0.6.0) |
| CLI-15 | Mappings, recipes, policies, load settings and translation-table overrides are edited as files against their published JSON Schemas and checked with `dlpp validate <file>`; the CLI has no interactive editor. Every MVP step in the workbench has a CLI or file-based path (AC-39). | P0 (MVP) |
| CLI-16 | **Distribution** (new in v0.6). A windowed Windows executable cannot write to a terminal, so the installers ship a separate console executable `dlpp` from the same bundle. Windows: `dlpp.exe` in a `bin` folder that the installer adds to the user's PATH (option, on by default, removed on uninstall). macOS: `dlpp` inside the .app (`Contents/MacOS/dlpp`), with an opt-in "Install command-line tool" action that links it into `~/.local/bin` and documents the full path. From source: `uv tool install` installs `dlpp` without PySide6, which is a `gui` extra (ADR-019). Preview builds include `dlpp` from 0.4.0. PyInstaller details (two executables in one bundle, signing and notarizing both) are TBC in the packaging spike. | P0 (0.4.0 preview; signed in 1.0.0) |
| CLI-17 | **Headless proof.** A CI job on Linux and Windows installs the package without the `gui` extra, asserts that `import PySide6` fails, and runs the CLI suite and the CLI side of the parity scenarios (CLI-01). It backs the import-linter rule that `cli` never imports PySide6. | P0 (0.1.0) |

### 15.2 Engineering standards and model policy (new in v0.4)

| ID | Standard | Priority |
|---|---|---|
| STD-01 | Python 3.14 minimum, in `pyproject.toml` (`requires-python = ">=3.14"`) and CI. | P0 |
| STD-02 | uv for environments, locking and running (`uv.lock` committed, `uv sync --frozen` in CI and packaging). | P0 |
| STD-03 | Venkat's Python 3.14 engineering standards (AGENTS.md core plus on-demand standards documents) are the coding standard for the repository and for coding agents working on it. | P0 |
| STD-04 | **Test-first, red then green** (tightened in v0.6). (1) Each intent's tests are written from TEST_PLAN before the code, run, and seen to fail for the intended missing behavior, not because of an import, fixture or syntax error. (2) The failing run (test names and failure lines, pasted, not summarized) is saved in the intent's `evidence/` folder; a test written after the code it covers does not count as test-first, and the report says so. (3) The intent closes only when the full suite, not just the new tests, passes and ruff (lint and format), mypy (STD-05) and import-linter are clean on Windows and macOS CI; GUI tests are part of that suite (GUI-08). (4) A release is tagged only when every intent in it is green on the full gate. Tools: pytest, pytest-qt, Hypothesis; coverage thresholds per the standards. | P0 |
| STD-05 | ruff for lint and format, mypy in strict mode for `core`, `engines`, `application` and `connectors`; Pydantic v2 for all persisted and exchanged models. All gates must pass before a commit. | P0 |
| STD-06 | **Model provenance policy.** Any optional ML model (NER, classification, embeddings, rerankers) is default-deny and needs an approval record: publisher, country of origin of the publisher, license, source repository, checksum and intended use. Models from Chinese-origin publishers are not allowed, including the Qwen, BGE and GTE families and their fine-tunes. | P0 |
| STD-07 | Fine-tuned or community checkpoints inherit the base model's provenance; a checkpoint whose base model is unknown is not allowed. GLiNER-style and Presidio pipelines are assessed per checkpoint, not per library. | P0 |
| STD-08 | The model allowlist is a versioned file in the repository; packaging and CI fail if a bundled or downloadable model is not on it. No model downloads at runtime unless the user starts them and the model is on the allowlist. | P0 |

## 16. Testing and acceptance

### 16.1 Test strategy

CLI and UI scenario parity tests run the same suites through both clients (CLI-01). Unit/property tests cover parser, transformations, lineage, deterministic keying, uniqueness collisions, null semantics and mapping rules. Golden tests compare canonical payloads and results across adapters. Contract tests model pagination, API limits, errors, partial failures, token refresh, graph rollback, halted graphs, Bulk 2.0 lifecycle and unknown submissions. Integration tests use authorized sandbox/scratch orgs only with synthetic data; never rely on production customer samples. UI tests exercise keyboard workflows, cancel, retry, close/reopen and user approvals. Security tests inject raw fields, secrets, malicious recipes, alternate payloads, stale org metadata and unsupported binaries. Performance fixtures include 100k, 1M and wide/large-file datasets. Require CI for both OS packaging, offline and connected modes. A headless job runs the CLI suite without PySide6 installed (CLI-17), and the GUI layer has its own tests (§16.1.1).

### 16.1.1 GUI test layer (new in v0.6)

Most behavior is tested in the services, where it lives. The GUI tests check what only the GUI can get wrong: wiring, visible state, the safety flows a user actually clicks through, accessibility and packaging.

| ID | Requirement | Priority |
|---|---|---|
| GUI-01 | **Thin GUI.** Widgets hold no business rule; each screen talks to application services through a small view model or presenter, tested without widgets where possible. A rule found only in a widget is a defect. | P0 |
| GUI-02 | **Widget and flow tests** with pytest-qt in `tests/gui` and `tests/e2e`, using injected fake services and a fake transport that fails on any non-GET; waits use `qtbot.waitSignal` or `qtbot.waitUntil`, never sleeps. They run on Windows and macOS CI with the native platform plugin and on Linux CI with `QT_QPA_PLATFORM=offscreen` set in the job only, never in the app or release builds (Profile D). Native GUI runs on hosted Windows and macOS runners are TBC in the first CI intent. | P0 (0.2.0) |
| GUI-03 | **Model tests.** `QAbstractItemModelTester` runs against every custom model: the environment tree and its filter proxy, the virtual data grid, results grids, mapping models and the jobs list, with inserts, removals, resets, sorting and filtering. | P0 (0.2.0) |
| GUI-04 | **Safety flows through real widgets.** Production banner and marking that does not rely on color (text or icon present); typed confirmation and approval bound to the plan hash, with a plan change while the dialog is open voiding it; strict privacy mode refusing connected writes (REL-03); Quick Load refusing in strict mode (QL-04); switching the tree selection never retargets an open plan or job (ENV-08); raw reveal is explicit and logged without values; cancel, retry, close and reopen during a job with no duplicate submission; from V1, the SQL console refusing writes (SQL-02). | P0 (0.4.0; console in V1) |
| GUI-05 | **Accessibility checks.** A test walks each screen's widget tree and fails on any interactive widget without an accessible name; keyboard Tab order reaches every action and focus stays visible; status never relies on color alone. A manual screen-reader pass (NVDA on Windows, VoiceOver on macOS) runs once per release. | P0 (0.2.0 onward) |
| GUI-06 | **A few screenshot comparisons.** About six key screens (home, Environment Manager, data grid, validation, load approval, a Quick Load step) in light and dark themes, rendered with synthetic data at a fixed size and font, compared with a tolerance on Linux offscreen as the single reference platform. Kept few because pixel tests are brittle; baselines change only in a reviewed pull request. | P1 (0.4.0) |
| GUI-07 | **Packaged smoke test** each release on a real display, on each supported OS: install the EXE or open the DMG, launch, open the synthetic demo workspace, run one offline recipe and check its row count, quit cleanly; then run `dlpp --version` and one offline command from the installed console executable (CLI-16). Automated where a runner allows; otherwise a scripted checklist in RELEASE.md with evidence saved. | P0 (0.4.0 preview; every release) |
| GUI-08 | GUI tests are part of the full gate (STD-04): an intent that changes `ui/` adds or updates GUI tests, and its red run includes them. | P0 |

### 16.2 V1 release acceptance criteria

| Test | Expected outcome |
|---|---|
| AC-01 Import CSV with leading-zero IDs, malformed rows and blanks | Raw lexical values preserved; invalid rows reported; exact counts |
| AC-02 Transform, undo and replay recipe | Raw artifact unchanged; repeatable result and provenance |
| AC-03 Deduplicate conflicting external keys | Preview and explicit survivor selection; no silent loss |
| AC-04 Mask names, TIN, DOB, addresses, phone and email | Approved strategies applied; safe fixture exhaustion blocks; no live contact channel generated intentionally |
| AC-05 Same member across Contact and Case | Same scoped pseudonym; unique members with identical names remain distinct; separate project keys isolate outputs |
| AC-06 Missing field policy, unsupported content or altered artifact | Strict upload blocked across every adapter and retry path |
| AC-07 Try strict upload to production or unknown environment | No remote write; verify org identity at submit |
| AC-08 Validate record-type picklists, missing required values and read-only fields | Correct diagnostics; label UI policy vs data API constraints |
| AC-09 Load via REST Collections and Bulk 2.0 | Normalized outcomes match actual committed records; account for all input units |
| AC-10 HTTP success with per-record failures, timeout after submit | Partial/unknown states correct; no blind replay |
| AC-11 Restart during bulk job | Recover handle and monitor without resubmission |
| AC-12 Correct and retry a confirmed failure | New version approved; only safe units sent; privacy gate re-run |
| AC-13 Cross-org parent-child transfer | Target references correct; source org IDs not used as target lookup IDs |
| AC-14 Composite Graph pilot (if shipped) | Test 500-node boundary, graph failure rollback, independent success, halted graph, invalid depth and unsupported resource; no atomicity-breaking split |
| AC-15 Bulk 1.0 serial pilot (if shipped) | Explicit serial job; lock recovery and result correlation validated |
| AC-16 GraphQL pilot (if shipped) | Version/object coverage, pagination, partial errors, nested output semantics; mutations gated separately |
| AC-17 Scan logs, temp files and support bundle | No plaintext secrets or uncontrolled raw artifacts; cleanup behavior verified |
| AC-18 Install on clean supported OS hosts | Signed installer, launch without separate Python/Java, upgrade and uninstall tested; retention choice clear |
| AC-19 Performance benchmark | Document timing, memory and known constraints; do not publish unmeasured claims |
| AC-20 Environment registry scale and persistence | Create two clients, 20 org families in one client and 6+ environments per family; search, expand/collapse, rename, restart and restore selection without credential leakage; reject a second production leaf |
| AC-21 Verify and switch environments | Mismatched org/type blocks connection activation; switching tree selection never changes an existing plan or active job; approval displays pinned source and destination breadcrumbs and IDs |
| AC-22 Client isolation | Deny cross-client source/target plans, artifact access, stale cache use and credential reuse through UI and application-service tests; no other-client results in recents or search of scoped data |
| AC-23 Sandbox refresh and rebind | Simulate changed org identity and stale target references; prior plan cannot run against replacement org; rebind creates new version, invalidates cache/mappings and requires reapproval |
| AC-24 Archive and registry export | Historical jobs remain attributable; archived nodes cannot launch new jobs; configuration export excludes secrets, data and masking maps; imported entries are unverified |
| AC-25 Sign-in fallback (CON-08–10) | Delegated CLI profile and JWT profile each verify org ID and user against the leaf binding; mismatch blocks; no token appears in keyring, workspace, logs, plan or process arguments; JWT profile cannot write to production; a simulated uninstalled-connected-app refusal shows the plain admin message |
| AC-26 Cross-org translation (XREF) | Owners by username with suffix rule, queues and record types by DeveloperName, price book entries by composite key resolve correctly; ambiguous and missing block; inactive owner blocks without permission; rebind invalidates the table; no source ID reaches a target payload |
| AC-27 Load settings (LDS) | Assignment-rule choice is always sent explicitly on REST; duplicate-rule header values reach REST requests; `#N/A` only for clear-intent fields on Bulk; date/time conversions match fixtures including DST edges; audit fields blocked without permission; over-length values block |
| AC-28 Mapping import (VAL-09–10) | Sample `.sdl` files (constants, multi-field constants, escaped spaces, export direction) and an Excel template import to equivalent mappings; malformed lines reported; nothing executes |
| AC-29 API budget (BUD) | Estimates for Collections and Bulk 2.0 fixtures match the documented formulas; plan blocks below threshold; a drop in remaining allocation between approval and submit stops the run |
| AC-30 Sampling (SMP) | Same manifest and seed reproduce the same sample; upward closure leaves no orphan lookups; caps bind as previewed; exclusion list honored; small-group warning fires on a crafted fixture |
| AC-31 Quick Load (QL) | An admin completes a single-object upsert in five steps on a sandbox; strict privacy workspace refuses Quick Load; a production target needs the production acknowledgement and a read-only target is refused (INT-148); the plan and journal are identical in form to a workbench plan |
| AC-32 Headless CLI (CLI) | The same scenario suite passes through UI services and CLI; a write without a matching approval record fails with the documented exit code; changed artifact invalidates approval; no secrets in arguments or output |
| AC-33 Encryption at rest (ENC, after DEC-04) | Strict mode blocks on an unencrypted volume; DuckDB files, temp files and restricted artifacts are unreadable without keys; key loss is reported plainly; `state.sqlite` holds no record values |
| AC-34 Standards and model policy (STD) | CI enforces Python 3.14, `uv sync --frozen`, ruff, mypy, import-linter and the full test suite on both OSs; each closed intent's `evidence/` holds a red run; the release check fails if any intent in the release is not green; packaging fails when a model not on the allowlist is bundled or referenced |
| AC-35 Load Advisor (ADV) | For a synthetic 200-account / 500-contact scenario and a 30,000-contact scenario, the advice orders parents first, names the external ID link, picks Collections and Bulk 2.0 respectively with the threshold cited, lists seeded blockers (orphans, missing required field, inactive picklist value) and an API cost matching AC-29's formulas; every line cites a check ID; offline mode marks org checks "not checked"; no advisor path creates, approves or runs a plan or makes a write call (asserted with a fake transport that fails on any non-GET) |
| AC-36 Sign-in methods (CON-01, 08, 11–13) | Delegated CLI then ECA PKCE each verify org ID and user against the leaf binding and block on mismatch; PKCE stores only a refresh-token reference in the keyring; no UI field, CLI option, settings key or profile schema accepts a password or security token (schema and CLI tests); if adopted in V1, device flow and client credentials profiles verify and bind the same way, client credentials never appear as an interactive option, and their secrets never reach the workspace, logs, plan or process arguments |
| AC-37 Local SQL console (SQL, CLI-10) | `INSERT`, `CREATE`, `COPY`, `ATTACH`, `INSTALL`, `LOAD`, `SET`, `PRAGMA` and multi-statement input are refused; `read_csv` or `read_parquet` of a path outside the snapshot, `ATTACH` of another workspace's or client's database and any HTTP URL fail; no other-client data is visible; in strict mode only masked views appear unless policy allows reveal; the audit event holds a fingerprint with every literal removed and no result values; a runaway query stops at its limit and on cancel; exported results carry a manifest with the highest source classification; `dlpp sql` gives the same results and refuses a query passed as an argument |
| AC-38 Storage split and preferences (STO) | A fresh install creates `preferences.toml`, `registry.sqlite` and, per workspace, `state.sqlite`, `data.duckdb` and `tmp/` in the documented places on both OSs; after a two-client session `preferences.toml` contains no path, name, ID, URL, token or record value; a corrupt file is renamed `.bak`, defaults load and the user is told; deleting it resets preferences only; recents of one client never show while another is active, and Clear recents empties them; the SQLite stores hold no record values, secrets or keys; a preference cannot loosen a client policy |
| AC-39 Headless CLI journey (CLI-11–17) | On a machine with only the CLI installed (no PySide6), create a client, environment and workspace; sign in with delegated `sf` CLI to a Developer Edition or scratch org; verify; import, map from a file, validate, plan, approve by typed confirmation and run a synthetic load, with documented exit codes at each step; the installed Windows `dlpp.exe` writes to the terminal; the macOS `dlpp` runs from its documented path |
| AC-40 GUI test layer (GUI-01–08) | Every custom model passes `QAbstractItemModelTester`; the GUI-04 safety flows pass through real widgets on Windows, macOS and Linux CI; every interactive widget has an accessible name and Tab order reaches every action on each screen; the screenshot set matches in both themes within tolerance; the packaged smoke test passes on each supported OS for the release |

MVP acceptance (0.4.0) is the subset of these criteria whose requirements are in the MVP column of §2: AC-01–03, AC-08–12 (without privacy-gate steps), AC-20–23, AC-24, AC-25 (CLI part), AC-26–29, AC-31, AC-32 (offline, read, plan and interactive run), AC-34–36, AC-38, AC-39 (without JWT), AC-40 (MVP screens), plus AC-17 for the MVP's logs and temp files. AC-04–07 and AC-33 belong to V1 with the privacy studio; AC-37 belongs to V1 0.6.0 (DEC-16).

Pilot with a synthetic regulated-industry dataset: 10k accounts, 30k contacts, 50k cases, with intentional duplicates, missing values, invalid picklists, reference orphans, sensitive structured fields and risky narratives. Separate small graph fixture for atomic household seeding. Track baseline native loader workflow against DataLoader++ for preparation time and errors, not merely raw throughput.

## 17. Packaging and open-source governance

Application source Apache License 2.0, including contribution and patent terms; dependencies have separate obligations. PySide6/Qt may be LGPLv3, GPLv3 or commercially licensed depending on modules/distribution [S13]. Review chosen Qt modules, dynamic linking/relinkability, notices, license text, corresponding source obligations and installer restrictions with qualified counsel. Do not claim a fully Apache-only binary distribution. Verify license of optional models, fixture datasets, installer tools and all transitive dependencies. No proprietary Salesforce code or trademarks presented as endorsement; review working name before launch.

Windows: native x64 executable installer (PyInstaller bundle with an installer builder) with a windowed app and a console `dlpp` on the PATH (CLI-16), Authenticode signing of both; macOS: architecture-specific signed .app in notarized DMG, Gatekeeper test and Apple Silicon support first. Build on target OS; CI matrix includes smoke tests, dependency scan, SBOM, checksums, release provenance and third-party notices. Signing credentials kept in protected CI secrets; no keys in repository. Prefer one-folder bundles where needed for license compliance, diagnostics and startup; no assumption that one-file bundling is appropriate. Install with least privilege. No mandatory auto-updater in V1; verified releases and explicit upgrade path, transactional schema migrations and recovery.

Public repo includes README, quickstart, architecture decisions, synthetic demo, contributor guide, code of conduct, SECURITY.md private vulnerability channel, issue templates, roadmap and release notes. No customer org screenshots, real PII or production credentials in issues. Check trademark use and publish independent-project disclaimer. Pilot with admin, consultant, QA and security reviewer cohorts.

## 18. Delivery roadmap

Venkat decided on December 9, 2026 to build a loader-first MVP first (DEC-01). Releases are listed in build order. Milestones (M0–M7) remain the capability gates that requirement tables refer to; §18.1 shows which release carries each. Releases are sequential capability gates, not fixed dates. Short architecture spikes come before library or API commitments. The repository's BUILD_PLAN.md holds the same releases; only the MVP is broken into intents (INT-001 onward) for now.

### 18.1 Releases

Release order after 0.4.0 changed on December 25, 2026 (Venkat): 0.5.0 now carries the drop-off chart, the MCP server over stdio and fake data for one object, and each later V1 release moves one place (privacy studio 0.6.0, loader completion 0.7.0, sandbox seeding 0.8.0, differentiated APIs 0.9.0). Strict privacy workspaces keep refusing connected writes (REL-03) until the privacy studio ships in 0.6.0. Bugs found in Venkat's 0.4.0 test runs go to patch releases 0.4.1 or 0.4.2 (Venkat, Dec 25), so they don't hold the 0.4.0 tag; each patch fix is made on its own branch from the 0.4.0 tag and carried into 0.5.0 too.

| Release | Track | Milestone content | Deliverables | Exit gate |
|---|---|---|---|---|
| 0.1.0 Foundation | MVP | M0 | Repo on Python 3.14 + uv + standards (STD-01–05), model allowlist (STD-08), core contracts, registry persistence, client-scoped workspace and artifact store, storage layout (§5.4: `registry.sqlite`, workspace `state.sqlite`, `data.duckdb`, `tmp/`), CLI skeleton, headless CI job without PySide6 (CLI-17), full-gate test-first rule (STD-04); spikes: wheels and packaging, sign-in (delegated `sf` CLI, ECA PKCE), encryption and volume detection | Gates green on Windows x64 and macOS Apple Silicon; spike evidence committed; DEC-02, DEC-03 decided; DEC-04 decided or explicitly deferred with the MVP storage rule in §18.2 |
| 0.2.0 Offline studio | MVP | M1 | Import (CSV, XLSX), virtual grid, profiling, transformations, recipes, exact dedup, clean export, drop/null field handling, Environment Manager dock (offline), `preferences.toml` and client-scoped recents (STO-02–04, STO-08), CLI offline and setup commands (CLI-11–13), GUI test harness (GUI-02, 03, 05) | AC-01–03, AC-20, AC-32 (offline), AC-34, AC-38; baseline performance measured |
| 0.3.0 Connected read | MVP | M3 (MVP subset) | Delegated CLI sign-in, then ECA PKCE; verification and binding; connect, switch, rebind; Describe/UI API; SOQL workbench; mapping and validation; `.sdl` and Excel mapping import; translation tables (build); CLI read commands, `dlpp login` and `verify` (CLI-14), and `advise` offline | AC-08, AC-21–26, AC-28, AC-36 (MVP part) |
| **0.4.0 MVP** | MVP | M4 (MVP subset) | Frozen plans and approval records; load settings; API router and budget preflight; job journal; REST Collections and Bulk 2.0 ingest and query; reconciliation and error workbench; Load Advisor (rule-based); Quick Load; CLI plan and interactive run; unsigned preview builds with the console `dlpp` (CLI-16); GUI safety flows, screenshots and packaged smoke (GUI-04, 06, 07) | AC-09–12, AC-27, AC-29, AC-31, AC-32, AC-35, AC-39, AC-40; one end-to-end run on a Developer Edition or scratch org with synthetic data |
| 0.5.0 Traceability, MCP and test data | V1 | — | Drop-off chart by stage (Prepare, Validate, Load) over row lineage and reconciliation; MCP server over stdio wrapping the `dlpp` commands, never running a load without a person's approval; made-up rows for one object from cached metadata | Every input row accounted for in the chart; the MCP server cannot start a load; fake rows pass Validate for the chosen object |
| 0.6.0 Privacy studio | V1 | M2 | Structured detection, policies, synthetic fixtures, deterministic identities, privacy gate, encryption at rest per DEC-04, CLI privacy commands | AC-04–07, AC-33 |
| 0.7.0 Loader completion | V1 | M3, M4 remainder | JWT bearer (CON-09); device flow and client credentials evaluation (CON-11, CON-12); REST Rows and Composite; soft delete; LDS-06, 07, 09; XREF-06–08 (per DEC-14); BUD-06; load-window checklist (§11.7, per DEC-14); unattended runs (CLI-06, per DEC-06); joins (PREP-07); QL-06, 07; read-only SQL console (SQL-01–11, CLI-10) | AC-25 (JWT part), AC-27 (audit fields), AC-36 (V1 part), AC-37 |
| 0.8.0 Sandbox seeding | V1 | M5 | Root population sampling (SMP), multi-object parent-child workflow and its fake data, target key mapping, graph planner and Composite Graph pilot | AC-13, AC-14, AC-30; Graph deferred if the pilot fails (DEC-11) |
| 0.9.0 Differentiated APIs | V1 | M6 | Bulk 1.0 serial adapter if a locking pilot warrants it, GraphQL explorer, optional sObject Tree evaluation | AC-15–16 for shipped adapters; nothing in 1.0 depends on them |
| **1.0.0 Public V1** | V1 | M7 | Hardening, signed and notarized installers, SBOM, docs, benchmark, usability and security review, open-source governance | AC-17–19 and every earlier gate; no unresolved critical security defect |
| V1.x | V1.x | — | In-place sandbox masking, local NER (allowlisted models only), advanced relationship cases, optional GraphQL writes, selected file transfer | Separate privacy and security acceptance |
| V2+ | V2 | — | Load Advisor LLM follow-up layer (ADV-10), Open in notebook export (NBK-01–04), later launch of a user-installed notebook tool (NBK-05), Metadata/Tooling advanced checks, conditional SOAP adapter, SDK, advanced synthetic data, optional AI suggestions, incremental CDC | Demonstrated demand and new threat model |

```mermaid
flowchart LR
    R1[0.1.0 Foundation and spikes] --> R2[0.2.0 Offline studio]
    R2 --> R3[0.3.0 Connected read]
    R3 --> R4[0.4.0 MVP loader]
    R4 --> R45[0.5.0 Traceability, MCP and test data]
    R45 --> R5[0.6.0 Privacy studio]
    R5 --> R6[0.7.0 Loader completion]
    R6 --> R7[0.8.0 Sandbox seeding]
    R6 --> R8[0.9.0 Serial and GraphQL]
    R7 --> V1[1.0.0 Public V1]
    R8 -. optional release gate .-> V1
    V1 --> V1x[V1.x]
    V1x --> V2[V2+]
```

### 18.2 MVP notes and effort

- **Storage before DEC-04.** Until DEC-04 is decided, the MVP keeps restricted artifacts (imports, result files) only in the client-scoped artifact root with owner-only permissions, runs the ENC-01 volume check as a warning, keeps `registry.sqlite` and `state.sqlite` free of record values (ENC-06), keeps `data.duckdb` and `tmp/` inside the owner-only workspace folder, and offers delete-on-close retention. The first intent that writes Salesforce result files (INT-036) needs DEC-04 answered or this interim rule confirmed by Venkat.
- **v0.6 effect on the MVP.** The storage split adds no intents: INT-006 builds `registry.sqlite` (STO-05), INT-007 builds the workspace `state.sqlite`, `data.duckdb`, `tmp/` and UUID folders (STO-06, 07, 09), and INT-012 adds `preferences.toml` and client-scoped recents (STO-02–04, 08). Each gains a few done-when lines; the MVP stays at 46 intents and 120–160 hours. The SQL console is about 4 intents in V1 0.6.0: enforcement spike, console engine and views, console UI, then CLI, audit and export path with AC-37. DEC-16 (decided December 12, 2026) keeps it out of the MVP.
- **v0.6 round 2 effect on the MVP.** About 3 more intents: CLI setup commands (CLI-11–13, 0.2.0), the GUI test harness (GUI-02, 03, 05, 06 tooling, 0.2.0), and the packaged smoke test with the headless CLI journey (GUI-07, AC-39, 0.4.0). `dlpp login` folds into the two sign-in intents, the headless CI job into the repo skeleton intent, the two-executable bundle into the packaging spike and preview builds, and the GUI-04 flows into the screens they test, each adding an hour or two. Planning total: about 49 intents, 135–180 hours, 9–12 weeks part-time.
- **What the MVP leaves out on purpose:** masking and strict privacy mode, soft delete, Composite and Composite Graph, JWT and unattended CI writes, sampling, signed installers. REL-03 blocks privacy-protected transfers until V1.
- **Effort (planning only, not a commitment).** MVP: 46 intents (INT-001 to INT-046), each one or two days of part-time work and usually one build step (some split into a and b), about 120–160 hours of supervised build time, about 8–11 weeks part-time. This is about a week more than v0.4's loader-first estimate, for the Load Advisor and the second sign-in method. Full V1 after the MVP: about 64–94 further steps including the SQL console, 3–4.5 months part-time. Expect one or two review cycles per intent. Reuse candidates: Bulk 2.0 and Excel mapping code from the Salesforce migration toolkit, and the PySide6 wizard patterns from the transcript story mapper.

## 19. Risks and architecture decisions

| Decision / risk | Proposed mitigation |
|---|---|
| ADR-001 Local-first instead of hosted processing | No required cloud service; managed-host deployment prerequisite for raw regulated data |
| ADR-002 REST-first multi-API router | Capability registry, explicit atomicity, testable transport adapters; SOAP only when justified |
| ADR-003 Privacy engine before loader parity | Strict release gate and identity contract early; prevent raw-data bypass across all routes. Release order amended by ADR-015 (v0.5): the privacy studio ships in V1, and REL-03 blocks privacy-protected transfers until then |
| ADR-004 Deterministic rules before AI | Reviewable recipes; optional suggestions later, not autonomous writes |
| ADR-005 Immutable raw + approved artifacts | Lineage, reproducibility and integrity checks; storage/retention management |
| ADR-006 Explicit graph units vs global rollback | Composite Graph pilot; stage bulk loads with compensating plans, no false atomicity claims |
| ADR-007 Avoid unverified token generation | Client-approved test fixtures; fail on exhaustion or conflicting validators |
| ADR-008 Three-level client estate registry | Stable client / org family / environment IDs; credential profiles are leaf details; versioned verified org binding, client-scoped storage and immutable job contexts |
| ADR-009 Delegated and non-interactive sign-in beside ECA | Delegated `sf` CLI tokens in memory only; JWT for CI with keys in keyring/CI secrets; every method ends in CON-04 verification and leaf binding; connected-app policies surfaced, never bypassed |
| ADR-010 Headless CLI from M1 over shared services | One rule set for UI and CLI; approval records bound to plan hash; unattended writes only with pre-approved plans and explicit client policy |
| ADR-011 Encryption at rest (proposed, pending DEC-04) | OS volume encryption gate in strict mode + DuckDB AES-GCM databases and temp files + Parquet modular encryption + AES-GCM envelope for other artifacts; plain SQLite state with no record values |
| ADR-012 Model provenance allowlist | Default-deny for optional models; no Chinese-origin models (Qwen, BGE, GTE families excluded); CI and packaging enforce the allowlist |
| ADR-013 Stable-key cross-org translation | Versioned translation tables by username/DeveloperName/composite keys; ambiguity blocks; table version bound into plan hash |
| ADR-014 Rule-based Load Advisor first, LLM layer optional and later | The advisor reuses router, preflight and budget engines and cites check IDs; it is read-only; a V2 LLM layer is opt-in, sees findings and schema only and cannot act |
| ADR-015 Loader-first MVP release order (DEC-01) | MVP 0.1.0–0.4.0 before the privacy studio; no reduced-safety mode (REL-02); strict privacy mode refuses connected writes until V1 (REL-03) |
| ADR-016 Sign-in method set | Delegated CLI then ECA PKCE in the MVP; JWT in V1; device flow and client credentials evaluated for V1; no username-password flow (CON-13) |
| ADR-017 Preferences in TOML, state in SQLite, data in DuckDB (accepted December 12, 2026, DEC-17) | One store per kind of state (§5.4); `preferences.toml` for global UI preferences with an allowlisted schema; app-level `registry.sqlite` and per-workspace `state.sqlite` with no record values; one `data.duckdb` per workspace; secrets only in the OS keyring. Deviates from Profile D's `QSettings` so the CLI can share defaults without PySide6 and preferences stay readable and testable |
| ADR-019 CLI installable and shipped without the GUI | PySide6 in a `gui` extra; installers ship a console `dlpp` beside the windowed app; a CI job proves the CLI runs with PySide6 absent (CLI-16, CLI-17) |
| ADR-018 Local SQL console instead of bundled Jupyter | Read-only console over console views in a locked-down DuckDB child process (V1); notebook export as an export (V2); never bundle or install a notebook server or kernel |
| OAuth and client IT restrictions | Verify ECA/redirect/SSO policies before build-out; support managed VDI and proxy constraints |
| Salesforce automation and record-lock surprises | Explain runtime limits, test synthetic representative workloads, serial fallback only after safe reconciliation |
| Re-identification / privacy detector false negatives | Full field classification, conservative exclusions, client review, threat-specific privacy evaluation |
| Packaging and license friction | Qt license review, OS build spike, signatures/notarization, supported-version matrix |
| Market fit and feature creep | Validate against competing products and real admins; ship standalone value before optional extensions |
| API drift and coverage gaps | Version pinning, capability probing, documented supported objects, regression tests against supported releases |
| Client blocks CLI's default connected app or JWT ECA | CON-10 plain message and admin path; ECA PKCE remains the preferred route |
| API allocation exhausted by other integrations mid-load | BUD-04/05 headroom and re-check at submit; partition plans; resume only through reviewed retry |
| Scope growth from parity features | Loader-first MVP (DEC-01, decided); parity settings P0 only where a migration commonly fails without them |
| Advisor read as a guarantee | Every line cites its check; "not checked" is shown, never implied as passed; advice never replaces preflight or approval (ADV-07–09) |
| SQL console used to move data around the privacy gate | Console shows no more than the Data Explorer; engine lock-down; results and notebooks are exports with manifest and audit; ships only after the spike passes (SQL-11) |
| GUI tests become flaky or brittle | Logic tested in services; GUI tests wait on signals, never sleep; screenshots few, one reference platform, tolerance, reviewed baselines (GUI-01, 02, 06) |
| Preferences file grows into a second registry | Allowlisted schema rejects unknown keys; scan test in CI (STO-02, STO-03, AC-38) |
| MVP mistaken for a masking tool | REL-03 and REL-04: strict privacy mode refuses connected writes; docs and UI describe the MVP as a loader |

### 19.1 Open decisions

Each decision has an owner (default Venkat), the milestone that needs it, and a recommendation where one exists. A decision is closed by recording the choice and date here and, where relevant, as an ADR.

| ID | Decision | Owner | Needed by | Options / recommendation |
|---|---|---|---|---|
| DEC-01 | Release shape: full V1 first, or loader-first MVP then privacy | Venkat | Before M1 | **Decided December 9, 2026: loader-first MVP first** ("Let's focus on MVP"). Recorded in §18 and ADR-015 |
| DEC-02 | Python version | Venkat | M0 | **Decided December 13, 2026: Python 3.14 minimum** ("Record both"), after the INT-002 spike confirmed PySide6-Essentials 6.12.1, Polars 2.2.0, DuckDB 2.0.1 and keyring 25.7.0 on CPython 3.14.6 for Windows x64 and macOS arm64 |
| DEC-03 | Qt modules and redistribution approach (LGPL compliance, one-folder bundles) | Venkat (with counsel for license review) | M0 | **Decided December 13, 2026: PySide6-Essentials (Widgets-only module set) in PyInstaller one-folder bundles** ("Record both"), proven by INT-002. Counsel license review before public release stays open |
| DEC-04 | Encryption at rest mechanism | Venkat | 0.1.0 spike (INT-004); answer or confirm the interim MVP storage rule (§18.2) before INT-036 | **Deferred for the MVP on December 14, 2026** ("Interim rule for MVP"): the MVP uses the §18.2 interim storage rule. The full mechanism (recommended §13.1 layering: OS volume gate + DuckDB encryption + Parquet modular encryption + AES-GCM envelope; no SQLCipher) stays open and is decided before 1.0 |
| DEC-05 | Approved OAuth registration and redirect model per client | Venkat | M3 | **Decided December 14, 2026: an External Client App per client with PKCE is the main way in, delegated `sf` CLI login is the fallback, and JWT is for CI only** ("Sure go ahead with 2 and 3 as per spec suggestion"). INT-003's live run backs it |
| DEC-06 | Whether headless writes are allowed at all in V1 (CLI-06) | Venkat | 0.7.0 | Recommend allow for sandboxes only, with pre-approved plan hashes; never production in V1. Open; the MVP has interactive approval only (CLI-05) |
| DEC-07 | Managed-host requirements for raw regulated data | Venkat | M2 | Document as client-specific deployment prerequisite |
| DEC-08 | Exact supported object/operation matrix for V1 | Venkat | M3 | Start with Account, Contact, Lead, Case, Opportunity, custom objects; Person Accounts and polymorphic owners behind capability flags |
| DEC-09 | Masking fixture governance (who approves fixture sets, how they are versioned) | Venkat | M2 | Fixtures versioned in repo for synthetic demos; client fixtures held per client, never in repo |
| DEC-10 | API auto-selection thresholds | Venkat | M4 | Set from benchmark; start with Salesforce's ~2,000-record guideline [S1, S2] |
| DEC-11 | Whether Composite Graph reaches V1 or V1.x | Venkat | M5 | Decide on pilot result (AC-14) |
| DEC-12 | Default owner policy for unresolved owners (XREF-03) | Venkat | M4 | **Decided December 14, 2026: block by default, with an optional default owner or queue named in each plan as the override** ("Okay blocking and giving a default owner as override will help"). No silent fallback to the running user (XREF-03) |
| DEC-13 | API budget thresholds (BUD-04) | Venkat | M4 | Warn below 20% remaining, block below 5%, overridable per client policy |
| DEC-14 | Keep or strike the beyond-review additions B1–B6 | Venkat | Before 0.3.0 (B3, B4 are in MVP load settings) | **Decided December 14, 2026: B1–B5 kept as written** ("Sure go ahead with 2 and 3 as per spec suggestion"). B3 (explicit assignment rule) and B4 (no silent truncation) are in the MVP; B1, B2 and B5 are in V1. B6 is answered by DEC-01 |
| DEC-15 | Whether V1 adopts device flow (CON-11) and client credentials (CON-12) | Venkat | 0.7.0 | Decide on the V1 evaluation: adopt only for a named client need that CON-08 and CON-09 cannot meet |
| DEC-16 | Release for the read-only SQL console (§6.1) | Venkat | Before 0.3.0 (MVP scope) | **Decided December 12, 2026: V1 0.6.0** ("Yes. I will go with your suggestion"), about 4 intents; not in the MVP. Moved to 0.7.0 with loader completion in the December 25 release order |
| DEC-17 | Accept `preferences.toml` instead of Profile D's `QSettings` (ADR-017) | Venkat | Before INT-012 (0.2.0) | **Decided December 12, 2026: accept** ("Yes. I will go with your suggestion"); note the exception in Profile D. Recorded in ADR-017 |

No estimate is a commitment; no benchmark or enterprise security certification has yet been performed.

## 20. References and glossary

Research reviewed December 9, 2026 (v0.5 additions [S30]–[S32] checked the same day; v0.6 additions [S33]–[S36] checked December 12, 2026). Salesforce limits and API availability depend on version, permissions, org configuration and licensing; verify current official documentation and actual capabilities during integration. The numerical limits above are documented platform limits, not product benchmarks.

- [S1] Salesforce Developers, [Accessing Object Data with Salesforce Platform APIs](https://developer.salesforce.com/blogs/2024/04/accessing-object-data-with-salesforce-platform-apis): API selection and REST resource comparison.
- [S2] Salesforce Developers, [Introduction to Bulk API 2.0 and Bulk API](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-intro.html), [Bulk API limits](https://developer.salesforce.com/docs/platform/salesforce-app-limits-cheatsheet/guide/salesforce-app-limits-platform-bulkapi.html), [Bulk API differences](https://developer.salesforce.com/docs/platform/api-asynch/guide/bulk-common-diff-two-versions.html), and [Bulk query](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-using-bulk-query.html).
- [S3] Salesforce Developers, [Composite Graph introduction](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-graph-introduction.html), [Composite Graph limits](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-graph-limits.html), [Using Composite Graph](https://developer.salesforce.com/docs/platform/api-rest/guide/using-resources-composite-graph.html).
- [S4] Salesforce Developers, [Composite resource](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-composite-post.html), [allOrNone behavior](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-allornone.html).
- [S5] Salesforce Developers, [sObject Collections create](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobjects-collections-create.html), [upsert](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobjects-collections-upsert.html), [sObject Tree](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobject-tree.html).
- [S6] Salesforce Architects, [Integration patterns](https://developer.salesforce.com/docs/atlas.en-us.integration_patterns_and_practices.meta/integ/integ_pat_patterns_platform.htm); Salesforce Developers, [Bulk API planning guidelines](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-planning-guidelines.html).
- [S7] Salesforce Developers, [UI API dependent picklists](https://developer.salesforce.com/docs/platform/user-interface/guide/ui-api-features-records-dependent-picklist.html).
- [S8] Salesforce Developers, [Object data access and API enforcement](https://developer.salesforce.com/docs/platform/object-reference/guide/obj-ref-data-access.html).
- [S9] Salesforce Developers, [GraphQL query limitations](https://developer.salesforce.com/docs/platform/graphql/guide/query-limits.html), [mutation schema](https://developer.salesforce.com/docs/platform/graphql/guide/mutations-schema.html), [mutation limitations](https://developer.salesforce.com/docs/platform/graphql/guide/mutations-limitations.html).
- [S10] Salesforce Developers, [OAuth and connected/external client apps](https://developer.salesforce.com/docs/platform/api-rest/guide/intro-oauth-and-connected-apps.html), [secure coding for OAuth apps](https://developer.salesforce.com/docs/platform/secure-coding/guide/secure-coding-connected-apps-eca.html).
- [S11] Salesforce Developers, [Pub/Sub API introduction](https://developer.salesforce.com/docs/platform/pub-sub-api/guide/intro.html), [event durability](https://developer.salesforce.com/docs/platform/pub-sub-api/guide/event-message-durability.html).
- [S12] HHS, [Guidance on HIPAA de-identification](https://www.hhs.gov/hipaa/for-professionals/privacy/special-topics/de-identification/index.html) (regulatory reference for client review).
- [S13] Qt, [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html), [Qt LGPL obligations](https://www.qt.io/licensing/open-source-lgpl-obligations); Apache, [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
- [S14] Salesforce Developers, [View Org Authentication Secrets](https://developer.salesforce.com/docs/atlas.en-us.sfdx_dev.meta/sfdx_dev/sfdx_dev_auth_view_secrets.htm): `sf org auth show-access-token`, non-interactive `--json`, secrets hidden from standard command output.
- [S15] Salesforce Admins, [Get ready for changes to connected app usage restrictions](https://admin.salesforce.com/blog/2025/get-ready-for-changes-to-connected-app-usage-restrictions) (September 2025): uninstalled connected apps blocked for most users; "Approve Uninstalled Connected Apps" and "Use Any API Client".
- [S16] Salesforce Developers, [Create an External Client App in Your Org (Salesforce CLI)](https://developer.salesforce.com/docs/platform/sfdx-dev/guide/sfdx-dev-auth-eca.html): JWT bearer flow with an ECA, certificate upload, admin pre-authorized users.
- [S17] Salesforce Developers, [System Fields](https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/system_fields.htm): setting audit fields on create, "Set Audit Fields upon Record Creation" and "Update Records with Inactive Owners" permissions, `SystemModstamp` not settable.
- [S18] Salesforce Developers, [Relationship Fields in a Header Row (2.0)](https://developer.salesforce.com/docs/platform/api-asynch/guide/relationship-fields-in-a-header-row-2-0.html).
- [S19] Salesforce Developers, [Assignment Rule Header](https://developer.salesforce.com/docs/platform/api-rest/guide/headers-autoassign.html) (`Sforce-Auto-Assign`).
- [S20] Salesforce Developers, [Bulk API 2.0 Create a Job](https://developer.salesforce.com/docs/platform/api-asynch/guide/create-job.html): `assignmentRuleId`, `columnDelimiter`, `lineEnding`, `externalIdFieldName`.
- [S21] Salesforce Developers, [Duplicate Rule Header](https://developer.salesforce.com/docs/platform/api-rest/guide/headers-duplicaterules.html) (`Sforce-Duplicate-Rule-Header`, API v52.0+).
- [S22] Salesforce Developers, [Prepare CSV Files (Bulk API 2.0)](https://developer.salesforce.com/docs/platform/api-asynch/guide/datafiles-prepare-csv.html): `#N/A` sets null.
- [S23] Salesforce Developers, [Valid Date Format in Records](https://developer.salesforce.com/docs/atlas.en-us.api_asynch.meta/api/datafiles_date_format.htm).
- [S24] Salesforce Developers, [Data Loader: Map Columns](https://developer.salesforce.com/docs/platform/data-loader-impl/guide/loader-columns.html) (`.sdl` mapping file format).
- [S25] Salesforce Developers, [REST API Limits resource](https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api/resources_limits.htm): `DailyApiRequests`, `DailyBulkApiBatches`, `DailyBulkV2QueryJobs`, `DailyBulkV2QueryFileStorageMB`; values accurate within five minutes.
- [S26] Salesforce Developers, [Understanding Bulk API 2.0 Ingest](https://developer.salesforce.com/docs/platform/api-asynch/guide/datafiles-understanding-bulk2-ingest.html): one batch per 10,000 records; 150,000,000 records per day.
- [S27] DuckDB, [Data-at-Rest Encryption in DuckDB](https://duckdb.org/2025/11/19/encryption-in-duckdb.html) (November 2025): AES-GCM-256/AES-CTR-256 from 1.4, WAL and temp-file encryption, not yet NIST-compliant.
- [S28] DuckDB, [Parquet Encryption](https://duckdb.org/docs/data/parquet/encryption) (modular encryption read/write).
- [S29] Qt, [Qt for Python release 6.10](https://www.qt.io/blog/qt-for-python-release-6.10-is-here): supports up to Python 3.13; 3.14 planned for 6.11.
- [S30] Salesforce Developers, [ExtlClntAppGlobalOAuthSettings (Metadata API)](https://developer.salesforce.com/docs/atlas.en-us.api_meta.meta/api_meta/meta_extlclntappglobaloauthsettings.htm): External Client App settings for the device flow and client credentials flow (API v60.0), JWT bearer by certificate, PKCE required by default.
- [S31] Trailhead, [Maintain Your Identity and Access Architect Certification for Winter '24](https://trailhead.salesforce.com/content/learn/modules/salesforce-architect-certification-maintenance-winter-24/maintain-your-identity-and-access-architect-certification-for-winter-24): OAuth 2.0 username-password flow blocked by default in orgs created in Summer '23 or later; client credentials suggested instead.
- [S32] Salesforce Developers Blog, [Using the Client Credentials Flow for Easier API Authentication](https://developer.salesforce.com/blogs/2023/03/using-the-client-credentials-flow-for-easier-api-authentication) (March 2023): consumer key and secret, run-as user, token response without a refresh token.
- [S33] DuckDB, [Securing DuckDB](https://duckdb.org/docs/2.0/operations_manual/securing_duckdb/overview.html): `enable_external_access = false` blocks file access, `COPY` and `ATTACH` of files; `allowed_directories` and `allowed_paths` set before that; extension autoload and autoinstall off; `disabled_filesystems` and `lock_configuration`; resource caps do not fully prevent denial of service.
- [S34] DuckDB, [Concurrency](https://duckdb.org/docs/2.0/connect/concurrency): one process may open a database read-write, or several processes read-only; enforced with file locks.
- [S35] marimo, [Using SQL](https://docs.marimo.io/guides/sql.html): SQL cells are Python (`mo.sql`); a DuckDB connection defined as a Python variable is discovered and selectable in SQL cells.
- [S36] platformdirs, [Platform details](https://platformdirs.readthedocs.io/en/stable/platforms.html): user config and data folders under `%LOCALAPPDATA%` on Windows and `~/Library/Application Support` on macOS.
- Salesforce, [Native Data Loader source repository](https://github.com/forcedotcom/dataloader), for behavior and parity research, not a code dependency.

| Term | Meaning |
|---|---|
| EDA | Exploratory data analysis |
| PII / PHI | Personally identifiable information / protected health information |
| TIN / EIN / ITIN | Taxpayer identification number / employer identification number / individual taxpayer identification number |
| Pseudonymization | Replacing identifiers while retaining potential linkage; not necessarily anonymization |
| Privacy gate | Enforced approval of exact outgoing artifact, complete required policy and verified destination |
| Composite Graph | Salesforce REST resource executing dependent record operations within graph-level transaction boundaries |
| GraphQL | Query/mutation interface based on a typed schema; not Composite Graph |
| SOQL | Salesforce Object Query Language |
| ECA | External Client App |
| PKCE | Proof Key for Code Exchange; OAuth protection for public clients such as desktop apps |
| JWT bearer flow | OAuth flow where a signed assertion, not a browser login, obtains a token; used for CI and headless runs |
| Load Advisor | Read-only service that explains load order, API choice, blockers and API cost for a scenario, citing the check behind each line |
| Device flow | OAuth flow where the user approves a sign-in code on another device; for hosts without a browser |
| Client credentials flow | OAuth flow for server-to-server calls; a consumer key and secret obtain a token that runs as an admin-chosen user |
| Intent (INT-NNN) | A step-sized unit of build work (one or two days) with scope, guardrails and a done-when, used in the repository's BUILD_PLAN |
| Delegated CLI login | Reusing an org the user already authorized in the Salesforce CLI; DataLoader++ obtains a short-lived token from the CLI and keeps it in memory only |
| Translation table | Versioned map from a source reference (owner, queue, record type…) to its target ID by a stable key |
| Approval record | A human approval bound to one plan hash; required for any write, including from the CLI |
| `.sdl` | Data Loader's field mapping file format |
| DEC | Open decision tracked in §19.1 |
| SQL console | Read-only screen for SQL over a workspace's console views, run in a locked-down DuckDB child process (§6.1) |
| Console view | A read-only view the app builds over workspace data for the SQL console, limited to what the Data Explorer would show |
| Query fingerprint | A query's text with every literal replaced by a placeholder; what the audit records instead of the raw SQL |
| marimo | An open-source Python notebook stored as a `.py` file; a target format for notebook export (NBK-01) |
| Red run | The saved failing test run that opens an intent (STD-04) |
| `QAbstractItemModelTester` | Qt test helper that checks a custom item model follows Qt's model rules |
| `preferences.toml` | The app's global UI preferences file; holds no paths, names, IDs or secrets (§5.4) |
| CDC | Change Data Capture |
| Lineage | Traceable association between source, transformed rows, payload and result |
| Preflight | Local and read-only checks; not a guarantee of server acceptance |
| Compensating operation | Subsequent corrective write; not a true rollback of a completed remote transaction |

---
End of proposed specification. Mermaid diagrams are editable source for Markdown renderers supporting Mermaid; they describe the intended design, not an implemented application.
