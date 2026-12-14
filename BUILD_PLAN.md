# Build plan

All releases in build order. Only the MVP releases (0.1.0 to 0.4.0) are broken into intents for now; V1 and V2 are listed with their scope and SPEC IDs, and get intents when the MVP ships. Source of truth for scope: [SPEC §2 and §18](docs/SPEC.md#18-delivery-roadmap).

**How to use it.** An intent is one step-sized unit of build work: one or two days part-time, one branch commit (or a and b sub-steps), ending at a concrete done-when. Work them in order. Each intent gets a folder `docs/intents/INT-NNN-slug/` made from `docs/intents/_template/` when it starts, and a row in `docs/delivery/intent-ledger.md` when it lands. A new idea goes to `docs/intents/BACKLOG.md`, not here.

**MVP size:** 54 intents, about 135 to 180 hours of supervised build time, about 9 to 12 weeks part-time (SPEC §18.2). INT-047 to INT-049 were added in SPEC v0.6 round 2, INT-050 and INT-051 on December 13, 2026, INT-052 on December 14, 2026 (from an outside code review, approved by Venkat) INT-053 the same day (Venkat: "Add INT-053 to MVP") and INT-054 that evening (Venkat: "Add INT-054"); they took the next free numbers rather than renumbering existing intents, so they sit in their release tables out of numeric order. Since December 13, 2026 the rows follow the approved CLI-first build order (docs/planning/build-order-v0.6.md, approved by Venkat): spikes first, a headless offline slice before any screen, then the UI intents. Work each table from top to bottom; the number is an ID, not a position. UI intents (012, 013, 014, 018, 023, 025, 031, 042, 043, 044) each stop for Venkat's hand check.

## MVP

### 0.1.0 Foundation

Branch `build/0.1.0-foundation`. Repo, gates, contracts and the spikes that de-risk the stack. Exit gate: SPEC §18.1 row 0.1.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-001 | Repo skeleton and gates | STD-01–05, STD-08, CLI-17, AC-34 | `uv run` works on Windows x64 and macOS arm64; `scripts/check.sh` runs every gate in TEST_PLAN §3, plus `scripts/ain/scan_secrets.py --tracked`, and fails on any one; import-linter contracts from ARCHITECTURE §2 exist and a planted bad import fails them; the model allowlist check fails on a test entry for a disallowed model; the data-dir guard fixture is in place; a headless CI job on Linux and Windows installs the package without the `gui` extra, asserts that `import PySide6` fails and runs the CLI suite (CLI-17). |
| INT-002 | Spike: wheels and packaging | STD-01, §17, CLI-16, [S29] | Evidence note shows whether PySide6, Polars, DuckDB and keyring install on Python 3.14 on both targets, and a hello-window one-folder bundle starts on each; any gap has an ADR and a SUPPORT_MATRIX update; one bundle holds both the windowed app and a console `dlpp`, and the console executable writes to a terminal on Windows (CLI-16, ADR-0019; PyInstaller details and signing both executables are TBC until this spike reports); DEC-02 (Python version) and DEC-03 (Qt modules and bundling) answered or raised. |
| INT-003 | Spike: sign-in | CON-01, CON-04, CON-08, CON-10 | Evidence note: `sf` JSON output contract and version floor for reading an org's access token; ECA PKCE loopback flow against a Developer Edition; the shape of a CON-10 restriction error; a recommendation for DEC-05 (OAuth registration per client) raised. |
| INT-005 | Core contracts and redacting logger | §5, §11.2, CLI-08, AC-17 | Pydantic models for dataset, artifact, plan, job, approval; typed errors; redacting logger; the redaction canary test passes with the planted-value list. |
| INT-008 | CLI skeleton and exit codes | CLI-01, CLI-07, CLI-08, STO-02–04 | `dlpp --version` and `--json`; exit-code table decided with an ADR (Profile A exception); secrets never accepted as arguments (test); CLI imports no PySide6 (import-linter); `preferences.toml` is read with `tomllib`, validated by a versioned Pydantic model that rejects unknown keys and written atomically, a corrupt file is renamed with a `.bak` suffix and defaults load with a message, and Reset preferences resets preferences only (STO-02); precedence is command-line option, then `DLPP_*` variable, then the file, then the default, and no preference loosens a client policy (STO-04); after a two-client session the file holds no path, name, ID, URL, token or record value (STO-03, AC-38 scan) (moved from INT-012 so the CLI and GUI share one preferences service). |
| INT-006 | Registry persistence | ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1, STO-01, STO-05, STO-08, ENC-06 | App-level `registry.sqlite` in the platform user data folder, opened only by the registry services, with foreign keys, transactional changes and migrations (STO-05); client, org family and environment CRUD with UUIDs; one production per family enforced; archive keeps history; `registry.sqlite` holds no record values or secrets (test); recents are client-scoped in `registry.sqlite` with Clear recents and Remember recents (STO-08), stored and cleared by the registry service (moved from INT-012). |
| INT-007 | Client-scoped workspace and artifact store | ENV-09, ENC-01, ENC-06, STO-06, STO-07, STO-09, §18.2 | Artifact root per client with owner-only permissions; `DLPP_DATA_DIR` honored; ENC-01 volume check warns; delete-on-close retention; isolation test proves one client cannot list another's artifacts; each workspace has its own `state.sqlite` with its own schema version and migrations, and the registry's workspace index verifies workspace ID and client on open (STO-06); each workspace has one `data.duckdb` opened read-write only by the workspace service, spill goes to its `tmp/` folder, startup recovery removes orphaned spill files, and no connection attaches another workspace's or client's database (STO-07, test); default workspace folders are `clients/<client-uuid>/workspaces/<workspace-uuid>/`, and choosing another location warns that the folder name is visible to the operating system and backups (STO-09). |
| INT-004 | Spike: encryption and volume detection | ENC-01–06, DEC-04 | Evidence note: BitLocker and FileVault detection results, DuckDB encryption and Parquet modular encryption round trips, cost per GB; recommendation for DEC-04 handed to Venkat. |

### 0.2.0 Offline studio

Branch `build/0.2.0-offline-studio`. Import, profile, prepare and export without a connection. Exit gate: SPEC §18.1 row 0.2.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-047 | CLI setup commands | CLI-11, CLI-12, CLI-13, ENV-01, ENV-02, ENV-06, ENV-09, ENV-10, STO-09 | `dlpp client` (create, list, show, rename, archive), `dlpp env` (create, list, show, archive) and `dlpp workspace` (create, list, show, archive, assign) call the same registry and workspace services as the UI, with parity tests (CLI-01); archive asks for typed confirmation in a terminal and never cascades to artifacts or jobs; one production leaf per org family is enforced from the CLI; `dlpp env list` shows connection state, verified org ID and production or read-only marking in text and never a token or secret reference value; `dlpp workspace list` is client-scoped, `assign` is the explicit assignment ENV-09 requires before connected use, and `--path` gives the STO-09 warning. |
| INT-009 | CSV import | EXP-01, §5.2 | CSV import with encoding and delimiter controls into an immutable raw artifact; lexical IDs preserved; malformed-file tests. |
| INT-011 | Profiling engine | EXP-03–06 | Counts, nulls, types, uniques, duplicates, summaries and flagged columns; exact vs sampled labelled; 1M-row fixture within SPEC §14 targets (measured, recorded). |
| INT-015 | Transform operations | PREP-01–03, PREP-05 | Declarative operations with explicit error policy; property tests on nulls, dates and casts; each writes a new artifact with lineage. |
| INT-016 | Recipe model | PREP-06, §7.2, CLI-09 | Recipe YAML (safe parse, versioned), replay, undo and redo; recipes are data only (test with a hostile recipe). |
| INT-017 | Exact duplicates | PREP-04 | Duplicates by row or business key with survivor review; conflict report. |
| INT-019 | Export and whole-field handling | PREP-09, §2 privacy row, PRV-06 (drop or null), LDS-04 (export format) | Clean CSV and Parquet export of a table with a manifest and no lineage column; drop (`exclude`), null (`null_columns`) or mark whole fields with `exclude_from_payload`, which keeps them in the table and leaves them out of every export; dates as `yyyy-MM-dd` and date-times in UTC as `yyyy-MM-ddTHH:mm:ss.SSSZ`; the export is recorded and logged without values. |
| INT-050 | Offline CLI commands | CLI-02, CLI-07, CLI-08, CLI-15, AC-32 (offline) | `dlpp import`, `dlpp profile`, `dlpp recipe run`, `dlpp validate <file>`, `dlpp diff` and `dlpp export` call the same services as the UI, with parity tests and `--json`; `dlpp diff` reports column and row changes and changed-cell counts by column, never values. Split from INT-019 on Dec 13. |
| INT-010 | XLSX import | EXP-01, T-06 | Read-only XLSX import with sheet selection; formulas read as values, no macros; malicious-file tests. |
| INT-051 | Delimiter guess and Parquet import | EXP-01 | CSV import guesses the delimiter from the file's first lines (comma, tab, semicolon, pipe, tilde and other single characters), shows its pick and lets the user confirm or override; `dlpp import` guesses by default, `--delimiter` overrides and the result reports the delimiter used; Parquet files import into a source and a table artifact with every value as text, lineage added and nested types refused; delimiters longer than one character stay out of scope. Added Dec 13 at Venkat's request (Parquet import pulled from V1). |
| INT-048 | GUI test harness | GUI-01, GUI-02, GUI-03, GUI-05, GUI-06 (tooling), GUI-08 | `tests/gui` runs pytest-qt with injected fake services and a fake transport that fails on any non-GET, waiting with `qtbot.waitSignal` or `qtbot.waitUntil` and never sleeping; CI runs it with the native platform plugin on Windows and macOS and with `QT_QPA_PLATFORM=offscreen` set in the Linux job only, never in the app or release builds (GUI-02; native runs on hosted Windows and macOS runners TBC); `QAbstractItemModelTester` passes on the environment tree and its filter proxy and the virtual data grid, with inserts, removals, resets, sorting and filtering (GUI-03); an accessibility test fails on any interactive widget without an accessible name and checks that Tab order reaches every action on the 0.2.0 screens (GUI-05); the screenshot comparison tool is chosen (TBC in SPEC) and baselines change only in a reviewed pull request (GUI-06 tooling); GUI tests run inside the full gate (GUI-08). |
| INT-012 | Desktop shell | §3.2, NFR accessibility, STO-02, STO-08 (UI), GUI-01 | Main window, navigation, theme, keyboard focus, status area; pytest-qt smoke; matches mockup 01; hand check; reads and writes `preferences.toml` through the INT-008 service and shows client-scoped recents from INT-006, with Clear recents and Remember recents in Settings; the shell takes its services by injection through a small view model or presenter, so the GUI test harness (INT-048) can pass fake services (GUI-01, GUI-02). |
| INT-013 | Environment Manager dock (offline) | ENV-01–08, ENV-10 | Tree with filter, context actions, details panel; connection states shown as not configured; matches mockup 02; hand check. |
| INT-014 | Virtual grid and profile view | EXP-02, EXP-05 | Virtualized table with search, filter, sort; profile view with drill-down to rows; 100k rows first page within 3 seconds; hand check. |
| INT-018 | Prepare screen | PREP-01–06 | Applied-steps panel, preview diff, edit and reorder; matches mockup 03; hand check. |
| INT-052 | Safe artifact writes, memory and wide profiling | STO-06, STO-07, EXP-05, §14 performance | Artifact writes go through a staging folder and are kept only when complete, with rollback and a startup check that removes leftovers, for imports and recipe quarantine outputs, in line with the INT-036 job journal; artifacts are written and checksummed as streams (running SHA-256) and transforms run lazily where Polars allows, so a table is not held in memory twice; profiling batches its aggregate queries and takes a lighter depth for wide tables; local benchmarks at 100K x 30, 1M x 30, 5M x 50 and 1M x 300 columns are recorded in the evidence, not run as CI gates. Each point is checked against the code first and dropped if already handled. Added Dec 14 from an outside code review (Venkat: "Go with that"); no new features. |
| INT-053 | Streaming recipe runs, import spill and memory guard | PREP-01–06, EXP-01, STO-07, §14 | Recipe steps run as Polars lazy plans with the streaming sink, quarantine as a second pass; exact duplicates run in DuckDB, which spills to `tmp/`; the workspace DuckDB gets a memory cap so imports spill; tables are written in row groups sized by their width; an import or recipe run that won't fit in memory or on disk is refused with a clear message before it starts; previews, quarantine files and one-commit writes behave as before; benchmarks before and after at the INT-052 sizes. Added Dec 14 (Venkat: "Add INT-053 to MVP", after "Use lazyframes may be ?"). |

Right after INT-018 and before INT-052, one fix (not a new intent): every import (CSV, Excel, Parquet), rename and new column refuses any name starting `__dlpp_`, not just `__dlpp_row`, since transforms and duplicate removal use other `__dlpp_` names; with regression tests, and further duplicate-removal tests (empty string versus null keys, several conflicting columns in one group, a large group, and input = survivors + quarantined + removed). Recorded against INT-009, INT-015 and INT-017 in the ledger. Done Dec 14 (382c47d, docs/delivery/review-fix-2026-12-14.md), also recorded against INT-010, INT-018 and INT-051.

### 0.3.0 Connected read

Branch `build/0.3.0-connected-read`. Sign in, verify, read schema and check data against a real org, without writing. Exit gate: SPEC §18.1 row 0.3.0.

Metadata cache freshness (decided Dec 14; CON-06, ENV-04, ENV-12). Metadata stays optional for offline prep and is fetched per object on demand, never as an org-wide pull. The INT-024 cache has no age or freshness checks yet; 0.3.0 adds them in four places:

1. **INT-024 addition, built first in 0.3.0:** each cache entry records when it was fetched; a cached object is revalidated with a conditional describe (If-Modified-Since), so an unchanged object costs one call with no body (304); the cache for an environment is cleared when its org ID, signed-in user or API version changes; `refresh(objects)` forces a fresh describe of named objects, for the submit check.
2. **INT-023:** each environment shows its metadata age ("fetched 3 days ago") and a Refresh metadata action (ENV-04); a rebind after a sandbox refresh clears the cache (ENV-12); fetches run in the background with progress and never block the screen.
3. **INT-032:** `dlpp schema pull` prints each object's age and takes `--refresh`.
4. **INT-035 (0.4.0):** right before submit, every object in the plan gets a fresh describe through `refresh(objects)` (CON-06), so a load never runs on old metadata.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-020 | Connection profiles and keyring | CON-02, CON-03, CON-07, CON-13, ENV-07 | Credential profiles store only keyring references; per-client keyring namespaces; no password or security token accepted in any schema, field or option (test). |
| INT-021 | Delegated `sf` CLI sign-in | CON-08, CON-04, CON-10, CLI-14, AC-36 | `sf` invoked as a subprocess with fixed arguments; access token kept in memory only; org ID and user verified against the binding; mismatch and CON-10 restriction tested with `FakeSfCli`; `dlpp login --method sf-cli --alias <alias>` and `dlpp verify` create and verify a profile with no display, and the first binding needs a typed confirmation of the org ID and type shown (CLI-14). |
| INT-054 | UI polish pass | §3.2, NFR accessibility, GUI-01, GUI-06 | One look on every OS: Qt's Fusion style under one shared stylesheet; spacing and font-size scales; hover, pressed and focus states; icons on the rail and main buttons (an icon set that needs a new library or bundled asset waits for Venkat's yes, with its license named); shared pill buttons and card panels later screens reuse; roomier tables with clamped rows and full text on hover, selected rows tinted with a colored bar; proper empty screens; all four skins keep passing the contrast checks; shell, Data and Prepare screens checked by screenshot against mockups 01 to 03 at 1,440 px with no sideways scroll; screenshots in the evidence; hand check. Added Dec 14 (Venkat: "Add INT-054"). |
| INT-024 | Schema service | §9.2, VAL-06 | Describe and UI API with cache keyed by org and API version; record types and dependent picklists; minimum API version recorded in SUPPORT_MATRIX. |
| INT-026 | Mapping engine | VAL-01, VAL-02 | Suggestions by API name, label and type; approved mapping artifact; operation-aware required fields and clear intent. |
| INT-027 | Validation checks | VAL-03, VAL-05, VAL-07, LDS-10 | Length, precision, dates, Booleans, restricted picklists, record types, duplicate keys; no silent truncation; readiness counts and row diagnostics. |
| INT-028 | Lookup validation | VAL-04 | Set-based, bounded lookup checks by target external ID; orphans reported; query count bounded (test). |
| INT-030 | Translation tables | XREF-01–05, XREF-09 | Owner, queue and record-type tables by stable key; ambiguous and missing block; table version bound into plan hash; report without source IDs. |
| INT-032 | CLI read commands and offline advise stub | CLI-04, AC-25 (read), AC-32 (read) | `dlpp env list|verify|schema pull|mapping check|xref build|budget estimate`; `schema pull` prints each object's metadata age and takes `--refresh`; parity tests; `advise` returns "not built" with exit code until INT-041. |
| INT-029 | `.sdl` and Excel mapping import | VAL-09, VAL-10 | Both formats parsed with documented errors; round trip to the internal mapping; synthetic sample files committed. |
| INT-022 | ECA PKCE sign-in | CON-01, CON-04, CON-05, CLI-14, AC-36 | Browser PKCE with loopback redirect; refresh token in keyring; verification and binding; refresh and revoke paths tested with fake transport; one live run by Venkat; `dlpp login --method pkce` opens the system browser and prints the sign-in URL when no browser can be opened (CLI-14; terminal-only behavior TBC from the INT-003 spike). |
| INT-025 | SOQL workbench | §9.2, EXP-02 | Read-only SOQL with pagination into an artifact; literals never logged; matches mockup 05; hand check. |
| INT-023 | Connect, verify, switch and rebind | ENV-04, ENV-06, ENV-08, ENV-11, ENV-12 | Connection states, verify action, source and target selectors with breadcrumbs, rebind after sandbox refresh invalidates plans and clears the metadata cache; metadata age and a Refresh metadata action per environment; metadata fetches run in the background with progress and never block the screen; matches mockup 04; hand check. |
| INT-031 | Mapping and Validation screens | VAL-01–07, XREF-03 | Mapping editor and validation results with drill-down; matches mockups 06 and 07; hand check. |

### 0.4.0 MVP loader

Branch `build/0.4.0-mvp-loader`. Approved plans, Collections and Bulk 2.0 writes, results, Load Advisor and Quick Load. Exit gate: SPEC §18.1 row 0.4.0.

| Intent | What | SPEC | Done when |
|---|---|---|---|
| INT-033 | Frozen plans and approval records | CLI-05, §11.2, AC-11, AC-24 | Plan hash covers artifact, mapping, settings, translation version and binding; approval bound to hash; any change voids it; production read-only by default (tests). |
| INT-034 | Load settings and serializers | LDS-01–05, LDS-08, LDS-10 | Assignment rule always explicit; duplicate-rule header; insert-nulls only for clear-intent fields; time zone and date rules; CSV options; serializer golden tests per adapter. |
| INT-035 | API router and budget preflight | §9.3, BUD-01–05, DEC-10, AC-29 | `ApiRouter.recommend()` with threshold and reason; `/limits` read; estimates per adapter; warn and block headroom; re-check at submit, including a fresh describe of every object in the plan (CON-06). |
| INT-036 | Job journal and recovery | §11.2, §11.4, T-09, §18.2 | Job state machine with unknown-outcome state; recovery after forced stop; no automatic resubmit. Needs DEC-04 answered or the interim storage rule confirmed before result files are written. |
| INT-037 | REST Collections adapter | §9.3, LDS-05 | Insert, update, upsert up to 200 per request with explicit allOrNone; contract tests for partial failure and errors. |
| INT-038 | Bulk 2.0 ingest adapter | §9.3, LDS-05, LDS-08 | Job lifecycle, partitioning by bytes and records, polling, results download; contract tests incl. unknown submission. |
| INT-040 | Reconciliation, error workbench and retry | §11.3, §11.4, AC-12 | Normalized outcomes per record, error categories, retry set as a new plan needing its own approval. |
| INT-045 | CLI plan and interactive run | CLI-05, CLI-07, AC-32 | `dlpp plan create|show` and `dlpp run` with typed confirmation; `--yes` never approves (test); exit codes per INT-008 ADR. |
| INT-041 | Load Advisor engine and `dlpp advise` | ADV-01–09, ADV-11, AC-35 | Advice for the 200/500 and 30,000 synthetic scenarios matches AC-35; every line cites a check; offline mode marks "not checked"; `ReadOnlyTransport` proves no write; Markdown and JSON export. |
| INT-039 | Bulk 2.0 query adapter | §9.3, EXP-01 | Query jobs with paged results into an artifact; contract tests. |
| INT-042 | Jobs and Errors screens | §11.3, ENV-06, GUI-04 | Job list, progress, cancel, results and error workbench; matches mockup 08; hand check; GUI-04 flows pass through real widgets: cancel, retry, close and reopen during a job with no duplicate submission, switching the tree selection never retargets an open job (ENV-08), and raw reveal is explicit and logged without values. |
| INT-043 | Load Advisor screen | ADV-01–09, §3.2, GUI-04 | Scenario form, advice with check IDs, "Create draft plan" pre-fills only; matches mockup 09; hand check; GUI-04 flows pass through real widgets: production marking shows as text or an icon, not color alone, and switching the tree selection never retargets an open plan (ENV-08). |
| INT-044 | Quick Load | QL-01–05, QL-08, REL-03, GUI-04 | Five-step guided load on the same services; strict privacy mode refuses connected writes (test); Check step shows advisor summary; matches mockup 10; hand check; GUI-04 flows pass through real widgets: production banner and marking that does not rely on color, typed confirmation and approval bound to the plan hash with a plan change while the dialog is open voiding it, strict privacy mode refusing connected writes (REL-03) and Quick Load refusing in strict mode (QL-04). |
| INT-049 | Packaged smoke and headless CLI journey | GUI-06, GUI-07, CLI-15, CLI-16, CLI-17, AC-39, AC-40 | On a machine with only the CLI installed (no PySide6), the AC-39 journey passes: create a client, environment and workspace, sign in with delegated `sf` CLI to a Developer Edition or scratch org, verify, import, map from a file, validate, plan, approve by typed confirmation and run a synthetic load, with documented exit codes at each step (live part run by Venkat); the installed Windows `dlpp.exe` writes to the terminal and the macOS `dlpp` runs from its documented path; every MVP workbench step has a CLI or file-based path (CLI-15); the packaged smoke test (GUI-07) passes on the INT-046 preview builds on a real display on each target, automated where a runner allows and otherwise as the RELEASE.md checklist with evidence saved; the six GUI-06 screenshot comparisons match in light and dark themes within tolerance on Linux offscreen; AC-40 holds for the MVP screens. |
| INT-046 | MVP acceptance and preview builds | REL-04, REL-05, CLI-16, AC subset in SPEC §16.2 | Synthetic end-to-end run on a Developer Edition or scratch org (Venkat); unsigned preview bundles for both targets with checksums, each holding the windowed app and the console `dlpp` (CLI-16); README and CHANGELOG describe a loader, not a masking tool; release checklist in RELEASE.md done. |

## V1

Intents are written when the MVP ships. Each release keeps every MVP rule; nothing here relaxes REL-02.

| Release | Scope | SPEC |
|---|---|---|
| 0.5.0 Privacy studio | Structured detection, masking policies, synthetic fixtures, deterministic identities, privacy gate and evidence, encryption at rest per DEC-04, CLI privacy commands | §8, PRV-01–07, ENC-01–06, CLI-03, AC-04–07, AC-33 |
| 0.6.0 Loader completion | JWT bearer; device flow and client credentials evaluation (DEC-15); REST Rows and Composite; soft delete; Set Audit Fields, serial processing, settings import; picklist translation and file-only translation tables (per DEC-14); BUD-06; load-window checklist (per DEC-14); unattended CI runs (per DEC-06); joins; Quick Load templates and open-in-workbench; read-only SQL console (DEC-16), about 4 intents: enforcement spike, console engine and views, console UI, then CLI (`dlpp sql`), audit and export path; the console ships only if the enforcement spike passes | CON-09, CON-11, CON-12, LDS-06, LDS-07, LDS-09, XREF-06–08, BUD-06, §11.7, CLI-06, PREP-07, QL-06, QL-07, §6.1, SQL-01–11, CLI-10, AC-25, AC-27, AC-36, AC-37 |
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

- Counsel review of Qt (LGPL) redistribution is open before public release (DEC-03, decided Dec 13, 2026 apart from this review).
- DEC-04 (encryption at rest) is open; INT-036 needs it answered or the interim storage rule (SPEC §18.2) confirmed.
- DEC-14 (keep or strike extras B1 to B5) was decided on December 14, 2026: kept as written, so B3 and B4 are built in 0.4.0 and B1, B2 and B5 wait for V1.
- Mockups 01 to 10 named by UI intents don't exist yet; draw them under `docs/diagrams/mockups/` before INT-012.
- Native GUI test runs on hosted Windows and macOS CI runners are TBC (SPEC GUI-02); settle in the first CI intent.
- PySide6 on Linux needs system Qt libraries (`libEGL.so.1` was missing in the cloud workspace); the Linux GUI job in INT-048 installs them.
- `uv audit` cannot reach its advisory service (api.osv.dev) from the cloud workspace, so the gate's audit step is blocked there, not passed; CI runs it on every push (green in INT-001's run).
- Starter text left from the ain-kit 0.2.0 refresh: unescaped pipes in the INT-032 and INT-045 rows, DEC-15 missing from CLAUDE.md rule 8, and no NBK rows in the V2 table.

### Later

- Signing both executables and notarizing the `.app` is TBC until signing certificates are approved (SPEC CLI-16, REL-05); INT-002 proved the two-executable bundle unsigned.
- Whether new orgs block the OAuth device flow by default is unconfirmed (TBC in SPEC CON-11); settle in the 0.6.0 evaluation.
- Code-signing certificate and Apple Developer membership are a cost for Venkat to approve before 1.0.0 (RELEASE.md).
- The screenshot comparison tool is TBC (SPEC §16.1.1); INT-048 picks it.
- How `dlpp login --method pkce` behaves in a terminal with no browser is TBC (SPEC CLI-14); the INT-003 sign-in spike settles it.
