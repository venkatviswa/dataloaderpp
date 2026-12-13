# Build plan

All releases in build order. Only the MVP releases (0.1.0 to 0.4.0) are broken into intents for now; V1 and V2 are listed with their scope and SPEC IDs, and get intents when the MVP ships. Source of truth for scope: [SPEC §2 and §18](docs/SPEC.md#18-delivery-roadmap).

**How to use it.** An intent is one step-sized unit of build work: one or two days part-time, one branch commit (or a and b sub-steps), ending at a concrete done-when. Work them in order. Each intent gets a folder `docs/intents/INT-NNN-slug/` made from `docs/intents/_template/` when it starts, and a row in `docs/delivery/intent-ledger.md` when it lands. A new idea goes to `docs/intents/BACKLOG.md`, not here.

**MVP size:** 46 intents, about 120 to 160 hours of supervised build time, about 8 to 11 weeks part-time (SPEC §18.2). UI intents (012, 013, 014, 018, 023, 025, 031, 042, 043, 044) each stop for Venkat's hand check.

## MVP

### 0.1.0 Foundation

Branch `build/0.1.0-foundation`. Repo, gates, contracts and the spikes that de-risk the stack. Exit gate: SPEC §18.1 row 0.1.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-001 | Repo skeleton and gates | STD-01–05, STD-08, AC-34 | `uv run` works on Windows x64 and macOS arm64; `scripts/check.sh` runs every gate in TEST_PLAN §3 and fails on any one; import-linter contracts from ARCHITECTURE §2 exist and a planted bad import fails them; the model allowlist check fails on a test entry for a disallowed model; the data-dir guard fixture is in place. |
| INT-002 | Spike: wheels and packaging | STD-01, §17, [S29] | Evidence note shows whether PySide6, Polars, DuckDB and keyring install on Python 3.14 on both targets, and a hello-window one-folder bundle starts on each; any gap has an ADR and a SUPPORT_MATRIX update; DEC-02 (Python version) and DEC-03 (Qt modules and bundling) answered or raised. |
| INT-003 | Spike: sign-in | CON-01, CON-04, CON-08, CON-10 | Evidence note: `sf` JSON output contract and version floor for reading an org's access token; ECA PKCE loopback flow against a Developer Edition; the shape of a CON-10 restriction error; a recommendation for DEC-05 (OAuth registration per client) raised. |
| INT-004 | Spike: encryption and volume detection | ENC-01–06, DEC-04 | Evidence note: BitLocker and FileVault detection results, DuckDB encryption and Parquet modular encryption round trips, cost per GB; recommendation for DEC-04 handed to Venkat. |
| INT-005 | Core contracts and redacting logger | §5, §11.2, CLI-08, AC-17 | Pydantic models for dataset, artifact, plan, job, approval; typed errors; redacting logger; the redaction canary test passes with the planted-value list. |
| INT-006 | Registry persistence | ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1, ENC-06 | SQLite registry with migrations; client, org family and environment CRUD with UUIDs; one production per family enforced; archive keeps history; `state.sqlite` holds no record values (test). |
| INT-007 | Client-scoped workspace and artifact store | ENV-09, ENC-01, ENC-06, §18.2 | Artifact root per client with owner-only permissions; `DLPP_DATA_DIR` honored; ENC-01 volume check warns; delete-on-close retention; isolation test proves one client cannot list another's artifacts. |
| INT-008 | CLI skeleton and exit codes | CLI-01, CLI-07, CLI-08 | `dlpp --version` and `--json`; exit-code table decided with an ADR (Profile A exception); secrets never accepted as arguments (test); CLI imports no PySide6 (import-linter). |

### 0.2.0 Offline studio

Branch `build/0.2.0-offline-studio`. Import, profile, prepare and export without a connection. Exit gate: SPEC §18.1 row 0.2.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-009 | CSV import | EXP-01, §5.2 | CSV import with encoding and delimiter controls into an immutable raw artifact; lexical IDs preserved; malformed-file tests. |
| INT-010 | XLSX import | EXP-01, T-06 | Read-only XLSX import with sheet selection; formulas read as values, no macros; malicious-file tests. |
| INT-011 | Profiling engine | EXP-03–06 | Counts, nulls, types, uniques, duplicates, summaries and flagged columns; exact vs sampled labelled; 1M-row fixture within SPEC §14 targets (measured, recorded). |
| INT-012 | Desktop shell | §3.2, NFR accessibility | Main window, navigation, theme, keyboard focus, status area; pytest-qt smoke; matches mockup 01; hand check. |
| INT-013 | Environment Manager dock (offline) | ENV-01–08, ENV-10 | Tree with filter, context actions, details panel; connection states shown as not configured; matches mockup 02; hand check. |
| INT-014 | Virtual grid and profile view | EXP-02, EXP-05 | Virtualized table with search, filter, sort; profile view with drill-down to rows; 100k rows first page within 3 seconds; hand check. |
| INT-015 | Transform operations | PREP-01–03, PREP-05 | Declarative operations with explicit error policy; property tests on nulls, dates and casts; each writes a new artifact with lineage. |
| INT-016 | Recipe model | PREP-06, §7.2, CLI-09 | Recipe YAML (safe parse, versioned), replay, undo and redo; recipes are data only (test with a hostile recipe). |
| INT-017 | Exact duplicates | PREP-04 | Duplicates by row or business key with survivor review; conflict report. |
| INT-018 | Prepare screen | PREP-01–06 | Applied-steps panel, preview diff, edit and reorder; matches mockup 03; hand check. |
| INT-019 | Export, drop/null fields and offline CLI | PREP-09, CLI-02, AC-32 (offline), §2 privacy row | Clean CSV export; drop, null or exclude whole fields; `dlpp import|profile|recipe run|recipe validate|diff|export` with UI and CLI parity tests. |

### 0.3.0 Connected read

Branch `build/0.3.0-connected-read`. Sign in, verify, read schema and check data against a real org, without writing. Exit gate: SPEC §18.1 row 0.3.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-020 | Connection profiles and keyring | CON-02, CON-03, CON-07, CON-13, ENV-07 | Credential profiles store only keyring references; per-client keyring namespaces; no password or security token accepted in any schema, field or option (test). |
| INT-021 | Delegated `sf` CLI sign-in | CON-08, CON-04, CON-10, AC-36 | `sf` invoked as a subprocess with fixed arguments; access token kept in memory only; org ID and user verified against the binding; mismatch and CON-10 restriction tested with `FakeSfCli`. |
| INT-022 | ECA PKCE sign-in | CON-01, CON-04, CON-05, AC-36 | Browser PKCE with loopback redirect; refresh token in keyring; verification and binding; refresh and revoke paths tested with fake transport; one live run by Venkat. |
| INT-023 | Connect, verify, switch and rebind | ENV-06, ENV-08, ENV-11, ENV-12 | Connection states, verify action, source and target selectors with breadcrumbs, rebind after sandbox refresh invalidates plans; matches mockup 04; hand check. |
| INT-024 | Schema service | §9.2, VAL-06 | Describe and UI API with cache keyed by org and API version; record types and dependent picklists; minimum API version recorded in SUPPORT_MATRIX. |
| INT-025 | SOQL workbench | §9.2, EXP-02 | Read-only SOQL with pagination into an artifact; literals never logged; matches mockup 05; hand check. |
| INT-026 | Mapping engine | VAL-01, VAL-02 | Suggestions by API name, label and type; approved mapping artifact; operation-aware required fields and clear intent. |
| INT-027 | Validation checks | VAL-03, VAL-05, VAL-07, LDS-10 | Length, precision, dates, Booleans, restricted picklists, record types, duplicate keys; no silent truncation; readiness counts and row diagnostics. |
| INT-028 | Lookup validation | VAL-04 | Set-based, bounded lookup checks by target external ID; orphans reported; query count bounded (test). |
| INT-029 | `.sdl` and Excel mapping import | VAL-09, VAL-10 | Both formats parsed with documented errors; round trip to the internal mapping; synthetic sample files committed. |
| INT-030 | Translation tables | XREF-01–05, XREF-09 | Owner, queue and record-type tables by stable key; ambiguous and missing block; table version bound into plan hash; report without source IDs. |
| INT-031 | Mapping and Validation screens | VAL-01–07, XREF-03 | Mapping editor and validation results with drill-down; matches mockups 06 and 07; hand check. |
| INT-032 | CLI read commands and offline advise stub | CLI-04, AC-25 (read), AC-32 (read) | `dlpp env list|verify|schema pull|mapping check|xref build|budget estimate`; parity tests; `advise` returns "not built" with exit code until INT-041. |

### 0.4.0 MVP loader

Branch `build/0.4.0-mvp-loader`. Approved plans, Collections and Bulk 2.0 writes, results, Load Advisor and Quick Load. Exit gate: SPEC §18.1 row 0.4.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-033 | Frozen plans and approval records | CLI-05, §11.2, AC-11, AC-24 | Plan hash covers artifact, mapping, settings, translation version and binding; approval bound to hash; any change voids it; production read-only by default (tests). |
| INT-034 | Load settings and serializers | LDS-01–05, LDS-08, LDS-10 | Assignment rule always explicit; duplicate-rule header; insert-nulls only for clear-intent fields; time zone and date rules; CSV options; serializer golden tests per adapter. |
| INT-035 | API router and budget preflight | §9.3, BUD-01–05, DEC-10, AC-29 | `ApiRouter.recommend()` with threshold and reason; `/limits` read; estimates per adapter; warn and block headroom; re-check at submit. |
| INT-036 | Job journal and recovery | §11.2, §11.4, T-09, §18.2 | Job state machine with unknown-outcome state; recovery after forced stop; no automatic resubmit. Needs DEC-04 answered or the interim storage rule confirmed before result files are written. |
| INT-037 | REST Collections adapter | §9.3, LDS-05 | Insert, update, upsert up to 200 per request with explicit allOrNone; contract tests for partial failure and errors. |
| INT-038 | Bulk 2.0 ingest adapter | §9.3, LDS-05, LDS-08 | Job lifecycle, partitioning by bytes and records, polling, results download; contract tests incl. unknown submission. |
| INT-039 | Bulk 2.0 query adapter | §9.3, EXP-01 | Query jobs with paged results into an artifact; contract tests. |
| INT-040 | Reconciliation, error workbench and retry | §11.3, §11.4, AC-12 | Normalized outcomes per record, error categories, retry set as a new plan needing its own approval. |
| INT-041 | Load Advisor engine and `dlpp advise` | ADV-01–09, ADV-11, AC-35 | Advice for the 200/500 and 30,000 synthetic scenarios matches AC-35; every line cites a check; offline mode marks "not checked"; `ReadOnlyTransport` proves no write; Markdown and JSON export. |
| INT-042 | Jobs and Errors screens | §11.3, ENV-06 | Job list, progress, cancel, results and error workbench; matches mockup 08; hand check. |
| INT-043 | Load Advisor screen | ADV-01–09, §3.2 | Scenario form, advice with check IDs, "Create draft plan" pre-fills only; matches mockup 09; hand check. |
| INT-044 | Quick Load | QL-01–05, QL-08, REL-03 | Five-step guided load on the same services; strict privacy mode refuses connected writes (test); Check step shows advisor summary; matches mockup 10; hand check. |
| INT-045 | CLI plan and interactive run | CLI-05, CLI-07, AC-32 | `dlpp plan create|show` and `dlpp run` with typed confirmation; `--yes` never approves (test); exit codes per INT-008 ADR. |
| INT-046 | MVP acceptance and preview builds | REL-04, REL-05, AC subset in SPEC §16.2 | Synthetic end-to-end run on a Developer Edition or scratch org (Venkat); unsigned preview bundles for both targets with checksums; README and CHANGELOG describe a loader, not a masking tool; release checklist in RELEASE.md done. |

## V1

Intents are written when the MVP ships. Each release keeps every MVP rule; nothing here relaxes REL-02.

| Release | Scope | SPEC |
|---|---|---|
| 0.5.0 Privacy studio | Structured detection, masking policies, synthetic fixtures, deterministic identities, privacy gate and evidence, encryption at rest per DEC-04, CLI privacy commands | §8, PRV-01–07, ENC-01–06, CLI-03, AC-04–07, AC-33 |
| 0.6.0 Loader completion | JWT bearer; device flow and client credentials evaluation (DEC-15); REST Rows and Composite; soft delete; Set Audit Fields, serial processing, settings import; picklist translation and file-only translation tables (per DEC-14); BUD-06; load-window checklist (per DEC-14); unattended CI runs (per DEC-06); joins; Quick Load templates and open-in-workbench | CON-09, CON-11, CON-12, LDS-06, LDS-07, LDS-09, XREF-06–08, BUD-06, §11.7, CLI-06, PREP-07, QL-06, QL-07, AC-25, AC-27, AC-36 |
| 0.7.0 Sandbox seeding | Root population sampling, multi-object parent-child workflow, target key mapping, graph planner, Composite Graph pilot | §12.1, §12.3, SMP-01–09, §9.4, AC-13, AC-14, AC-30, DEC-11 |
| 0.8.0 Differentiated APIs | Bulk 1.0 serial adapter if a locking pilot warrants it, GraphQL explorer, optional sObject Tree | §9.3, §9.5, AC-15, AC-16 |
| 1.0.0 Public V1 | Hardening, signed Windows installer and notarized DMG, SBOM, docs pass, benchmark, usability and security review, open-source governance | §14, §17, AC-17–19 |

## V1.x

| Scope | SPEC |
|---|---|
| In-place sandbox masking, local NER (allowlisted models only), advanced relationship cases, optional GraphQL writes, selected file transfer | §12.2, STD-06–08 |

## V2+

| Scope | SPEC |
|---|---|
| Load Advisor LLM follow-up layer (opt-in, findings and schema only, cannot act) | ADV-10, ADR-0014 |
| Metadata and Tooling advanced checks, conditional SOAP adapter, SDK or MCP server, advanced synthetic data, optional AI suggestions, incremental CDC | §9.3, §18.1 |

## Known issues

Add one line per issue under the release that will fix it. Remove the line in the commit that fixes it.

### Before 0.1.0

- Python 3.14 wheels for PySide6 are not confirmed on both targets (SPEC [S29]); INT-002 settles it.
- DEC-04 (encryption at rest) is open; INT-036 needs it answered or the interim storage rule (SPEC §18.2) confirmed.
- DEC-14 (keep or strike extras B1 to B5) is open; B3 and B4 are built in 0.4.0 as written unless Venkat strikes them before 0.3.0.
- Mockups 01 to 10 named by UI intents don't exist yet; draw them under `docs/diagrams/mockups/` before INT-012.

### Later

- Whether new orgs block the OAuth device flow by default is unconfirmed (TBC in SPEC CON-11); settle in the 0.6.0 evaluation.
- Code-signing certificate and Apple Developer membership are a cost for Venkat to approve before 1.0.0 (RELEASE.md).
