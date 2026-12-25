# DataLoader++ MVP build order (against spec v0.6)

December 13, 2026. Status: **proposed, waiting for Venkat's approval.** Nothing in `starter/` or `ain-kit/` was changed; the approved order is applied to BUILD_PLAN.md in Phase 2, on the refreshed starter that ain-kit v0.2.0 produces.

Inputs: `DataLoaderPP_SPEC_v0.6.md` (§0 change logs, §5.4, §15.1, §15.2, §16.1.1, §18, §19.1) and `starter/BUILD_PLAN.md` (written for v0.5's 46 intents).

## 1. Summary

- **49 intents**, as spec §18.2 says: the 46 from the starter plus 3 new ones. New intents get new IDs (INT-047 to INT-049) so no existing reference breaks; BUILD_PLAN order is the list order, not the number.
- **Order changes from the starter**: build CLI-first. The first usable slice is a headless offline studio (CSV in, profile, recipe, clean CSV out, all from `dlpp`) at position 15. That pushes the GUI, and the mockups it needs, about four weeks later than the starter plan, so missing mockups stop nothing in 0.1.0 or early 0.2.0.
- **One move inside v0.6**: `preferences.toml` and the STO-04 precedence go into INT-008 (CLI skeleton), and client-scoped recents into INT-006 and INT-007, instead of INT-012 (desktop shell). The CLI needs the precedence rule first, and it keeps a UI intent off the storage critical path. No intent count change.
- **Nothing blocks INT-001.** The build runs in this cloud workspace (Venkat, December 13: "Yes it can be in the cloud").

## 2. v0.6 additions mapped to intents

| v0.6 item | Lands in | Kind |
|---|---|---|
| STD-04 tightened (red run saved, full gate green before close) | INT-001 (gate script, evidence folder) and every intent via `ain close-intent` | Done-when line |
| CLI-17 headless proof (install without `gui` extra, `import PySide6` fails, CLI suite runs) | INT-001 (PySide6 in a `gui` extra from day one, ADR-019; check in `scripts/check.sh` and the CI workflow) | Done-when line |
| CLI-16 two executables (windowed app plus console `dlpp`) | INT-002 spike (prove one PyInstaller bundle can hold both), INT-046 (preview builds ship both) | Done-when lines |
| STO-01, STO-05 `registry.sqlite` app-level | INT-006 | Done-when line |
| STO-08 client-scoped recents | INT-006 (table and service), INT-007 (workspace open records a recent) | Moved from INT-012 |
| STO-06, 07, 09 workspace `state.sqlite`, `data.duckdb`, `tmp/`, UUID folders | INT-007 | Done-when line |
| STO-02, 03, 04 `preferences.toml`, allowlisted schema, precedence | INT-008 (AC-38 scan test lands with the first two-client test in INT-047) | Moved from INT-012 |
| STO-10 support bundle | Not MVP (P1); V1 hardening | — |
| CLI-11, 12, 13 `dlpp client`, `env`, `workspace` | **INT-047 new**, 0.2.0 | New intent |
| CLI-14 `dlpp login`, `verify` | INT-021 (`--method sf-cli`), INT-022 (`--method pkce`) | Done-when lines |
| CLI-15 file-based editing with `dlpp validate` and published JSON Schemas | INT-016 (recipe schema), INT-019 (`dlpp validate` command), INT-026 and INT-029 (mapping schema), INT-030 (xref overrides), INT-034 (load settings schema) | Done-when lines |
| GUI-01 thin GUI | Rule for every UI intent (CLAUDE.md and the intent template guardrails) | Rule |
| GUI-02, 03, 05 harness, model tester, accessibility walker; GUI-06 tooling | **INT-048 new**, 0.2.0, before INT-012 | New intent |
| GUI-04 safety flows through real widgets | INT-023 (ENV-08 no retarget), INT-042 (cancel, retry, reopen without duplicate submit; approval dialog voided by a plan change), INT-044 (Quick Load strict refusal) | Done-when lines |
| GUI-06 screenshot baselines, GUI-07 packaged smoke, AC-39 headless journey | **INT-049 new**, 0.4.0, before INT-046 | New intent |
| GUI-08 GUI tests in the full gate | Rule | Rule |
| SQL console (SQL-01 to 11, CLI-10, AC-37), notebook export (NBK) | V1 0.7.0 (was 0.6.0 per DEC-16; Dec 25 release order) and V2; not in this order | Out of MVP |

## 3. Proposed build order

Lanes: **C** = critical path, built in the cloud. **S** = spike with a part only Venkat can run (a real Windows or Mac machine, or a live Developer Edition org). **U** = UI intent, needs its mockup and a hand check. A spike's cloud part is done in order; its live part can run any time before the gate named.

### 0.1.0 Foundation

| # | Intent | Lane | Why here | Needs before start |
|---|---|---|---|---|
| 1 | INT-001 Repo skeleton and gates (+ CLI-17, STD-04) | C | Everything depends on the gate | Approval of this order; ain-kit v0.2.0 done |
| 2 | INT-002 Spike: wheels and packaging (+ two-executable bundle) | S | Highest risk in the stack: PySide6, Polars, DuckDB and keyring on Python 3.14 for both targets, and two executables in one bundle. A bad answer changes STD-01 or the packaging tool | Windows and macOS runs (see §5) |
| 3 | INT-003 Spike: sign-in | S | The MVP's first sign-in (delegated `sf` CLI) rests on how `sf` exposes an org's access token; that contract is unconfirmed, and CON-08 changes if it moved | Venkat's Developer Edition org and `sf` on his machine; raises DEC-05 |
| 4 | INT-005 Core contracts and redacting logger | C | Contracts every service uses | — |
| 5 | INT-008 CLI skeleton, exit codes, `preferences.toml` and precedence | C | CLI is the first client and the test harness for every service | — |
| 6 | INT-006 Registry persistence (`registry.sqlite`, recents) | C | Clients, families, environments | — |
| 7 | INT-007 Workspace and artifact store (`state.sqlite`, `data.duckdb`, `tmp/`, UUID folders) | C | Every import and export writes here | — |
| 8 | INT-004 Spike: encryption and volume detection | S | Feeds DEC-04, which INT-036 needs; DuckDB and Parquet round trips run in the cloud, BitLocker and FileVault detection need real machines | Windows and Mac runs |
| 8b | INT-067 Windows and macOS gate fixes | C | The 0.1.0 exit gate needs the Gate green on Windows and macOS; CI ran again on Dec 15 and failed there | CI back (repo public, Dec 15) |

0.1.0 exit gate: gates green on Windows x64 and macOS arm64, spike evidence committed, DEC-02 and DEC-03 decided, DEC-04 decided or deferred with the §18.2 interim rule.

### 0.2.0 Offline studio

| # | Intent | Lane | Why here | Needs before start |
|---|---|---|---|---|
| 9 | INT-047 **new** CLI setup commands (`dlpp client`, `env`, `workspace`; AC-38 two-client scan) | C | First thing Venkat can use; makes every later test set up state without a GUI | — |
| 10 | INT-009 CSV import | C | Start of the offline slice | — |
| 11 | INT-011 Profiling engine | C | | — |
| 12 | INT-015 Transform operations | C | | — |
| 13 | INT-016 Recipe model (+ recipe JSON Schema) | C | | — |
| 14 | INT-017 Exact duplicates | C | | — |
| 15 | INT-019 Export, drop/null fields, offline CLI (+ `dlpp validate`) | C | **Slice 1: headless offline studio usable end to end** | — |
| 16 | INT-010 XLSX import | C | Not needed for slice 1; needed before INT-029 Excel mappings | — |
| 17 | INT-048 **new** GUI test harness (pytest-qt, fake services, non-GET-failing transport, model tester, accessibility walker, screenshot tooling) | C | Harness before the first screen, so every UI intent is test-first | — |
| 18 | INT-012 Desktop shell (reads `preferences.toml`, window state) | U | | Mockup 01 |
| 19 | INT-013 Environment Manager dock (offline) | U | | Mockup 02 |
| 20 | INT-014 Virtual grid and profile view | U | | Mockup for the grid (starter names none; use 01's layout) |
| 21 | INT-018 Prepare screen | U | | Mockup 03 |

### 0.3.0 Connected read

| # | Intent | Lane | Why here | Needs before start |
|---|---|---|---|---|
| 22 | INT-020 Connection profiles and keyring | C | | DEC-14 decided Dec 14: B1 to B5 kept as written |
| 23 | INT-021 Delegated `sf` CLI sign-in (+ `dlpp login --method sf-cli`, `verify`) | C | Headless sign-in first | INT-003 evidence |
| 24 | INT-024 Schema service | C | | — |
| 25 | INT-026 Mapping engine (+ mapping JSON Schema) | C | | — |
| 26 | INT-027 Validation checks | C | | — |
| 27 | INT-028 Lookup validation | C | | — |
| 28 | INT-030 Translation tables | C | | DEC-12 decided Dec 14: block unresolved owners, optional plan default owner or queue |
| 29 | INT-032 CLI read commands and offline advise stub | C | **Slice 2: "will this file load into my org?" from the CLI**, read-only; `advise` was already built in INT-041, so this adds the four connected reads and schema freshness | — |
| 30 | INT-029 `.sdl` and Excel mapping import | C | | — |
| 31 | INT-022 ECA PKCE sign-in (+ `dlpp login --method pkce`) | S | Second method, off the critical path; done Dec 15 on local checks | One live run by Venkat; DEC-05 decided Dec 14 (ECA PKCE main, `sf` fallback) |
| 32 | INT-025 SOQL workbench | U | Done Dec 15 on local checks, with the icon-only rail | Mockup 05 |
| 33 | INT-023 Connect, verify, switch, rebind (+ GUI-04 no retarget) | U | Done Dec 15 on local checks; disconnect revokes browser sign-ins | Mockup 04 |
| 34 | INT-031 Mapping and Validation screens | U | Done Dec 15 on local checks; cached metadata only, lookups when signed in | Mockups 06, 07 |
| 34b | INT-055 Row banding, polish pass two and add-client prompt | U | Done Dec 15 on local checks; Environment Manager rework ("+ Add" menu, row "…", one main button) | Mockups 02, 04 |
| 34c | INT-056 Design system and Data Explorer redesign | U | Done Dec 15 on local checks; first slice of the Dec 15 visual standard; other screens wait for Venkat's acceptance | Concept screens in reviews/2026-12-15-visual-redesign/ |
| 34d | INT-057 Home, header and status bar redesign | U | Done Dec 15 on local checks; second screen in the Dec 15 visual standard, after Venkat accepted the Data Explorer | Concept screen 01-Home in reviews/2026-12-15-visual-redesign/ |
| 34e | INT-058 Environment Manager redesign | U | Done Dec 15 on local checks; third screen in the Dec 15 visual standard, a page rather than a drawer as the concept draws it | Concept screen 02-Environment-Manager in reviews/2026-12-15-visual-redesign/ |
| 34f | INT-059 Prepare redesign | U | Done Dec 15 on local checks; fourth screen in the Dec 15 visual standard; recipe versions and drag to reorder left for later | Concept screen 04-Prepare in reviews/2026-12-15-visual-redesign/ |
| 34g | INT-060 SOQL workbench redesign | U | Done Dec 15 on local checks; fifth screen in the Dec 15 visual standard; query tabs, saved queries and field metadata left for later | Mockup 05 and the second outside review's SOQL notes |
| 34h | INT-061 Connections redesign | U | Done Dec 15 on local checks; sixth screen in the Dec 15 visual standard; the Environment Manager's connected state and banner stay as INT-058 drew them | Mockup 04 and the second outside review's Connections notes |
| 34i | INT-062 Mapping redesign | U | Done Dec 15 on local checks; seventh screen in the Dec 15 visual standard, with the Connect view (drag a column onto a field, arrows, search, one column to several fields) Venkat asked for the same day; the mapping engine, its file format and its tests stay | Mockup 06 and the second outside review's Mapping notes |
| 34j | INT-063 Validation redesign | U | Done Dec 15 on local checks; eighth screen in the Dec 15 visual standard: tiles with shares, a quality bar, an issue navigator and the offending cells washed; the checks, the service and their tests stay | Mockup 07 and the outside review's Validation notes |
| 34k | INT-064 Jobs redesign | U | Done Dec 15 on local checks; ninth screen in the Dec 15 visual standard: a searchable job history, the outcome first with the next actions, and Overview, Errors, Records, Timeline and Artifacts tabs; the services and their tests stay | Mockup 08 and the outside review's Jobs notes |
| 34l | INT-065 Advisor redesign | U | Done Dec 15 on local checks; tenth screen in the Dec 15 visual standard: a decision summary, then expandable Load order, API recommendation and Risks cards with rule IDs; the advisor service, its rules and their tests stay | Mockup 09 and the outside review's Advisor notes |

### 0.4.0 MVP loader

| # | Intent | Lane | Why here | Needs before start |
|---|---|---|---|---|
| 35 | INT-033 Frozen plans and approval records | C | Safety core before any write path | — |
| 36 | INT-034 Load settings and serializers (+ load settings JSON Schema; B3, B4) | C | | DEC-14 decided: B3 and B4 as written |
| 37 | INT-035 API router and budget preflight | C | | DEC-10 and DEC-13 defaults accepted |
| 38 | INT-036 Job journal and recovery | C | Journal and unknown-outcome state exist before any submission | **DEC-04 answered or interim rule confirmed** |
| 39 | INT-037 REST Collections adapter | C | | — |
| 40 | INT-038 Bulk 2.0 ingest adapter | C | | — |
| 41 | INT-040 Reconciliation, error workbench (service) and retry | C | Needed to read the first write's results | — |
| 42 | INT-045 CLI plan and interactive run | C | **Slice 3: first approved write from the CLI** (contract tests in the cloud; the live run is Venkat's) | — |
| 42b | INT-066 Plan create and run: sending rows (split out of INT-045 on Dec 15) | C | The first approved write; gives the Quick Load window its runner. Done Dec 15 on local checks, with INT-070's final checks folded in | INT-023 (done) |
| 43 | INT-041 Load Advisor engine and `dlpp advise` | C | | — |
| 44 | INT-039 Bulk 2.0 query adapter | C | | — |
| 45 | INT-042 Jobs and Errors screens (+ GUI-04 cancel, retry, reopen, approval dialog) | U | Done Dec 15 on local checks; cancel, retry and reopen built; the approval dialog moves to the run step with `dlpp run` | Mockup 08 |
| 46 | INT-043 Load Advisor screen | U | Done Dec 15 on local checks; schema snapshot advice by default, connected on request; Create draft plan waits for plans from the window | Mockup 09 |
| 47 | INT-044 Quick Load (+ GUI-04 strict refusal) | U | Part 1 (service, every gate) and part 2 (the page in the Dec 15 visual standard) done Dec 15 on local checks; Run sends nothing until INT-066 gives the window its runner | Mockup 10 |
| 48 | INT-049 **new** Packaged smoke, screenshot baselines, headless CLI journey (GUI-06, GUI-07, AC-39) | S | | Windows and Mac display runs |
| 49 | INT-046 MVP acceptance and preview builds (both executables) | S | | Venkat's synthetic end-to-end run on a Developer Edition or scratch org |
| 50 | INT-068 Pin the mapping version through Quick Load and plan create | C | P0: validation and plan must use the same mapping version. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 15 on local checks | — |
| 51 | INT-069 Unknown validation results and the full warning count at approval | C | P0: unknown results reached approval. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Venkat chose allow after an on-screen confirm. Done Dec 15 on local checks | — |
| 51a | INT-076 Prepare preview before any step, with removed spaces shown | U | P1: an empty preview before the first step, and a trim that looks like it changed nothing. From Venkat's Dec 15 hand check of 0.2.0; next after INT-069. Done Dec 15 on local checks | — |
| 51b | INT-077 Settings page: preferences and install details, laid out across the page | U | P2: Settings held a few controls in one corner. From Venkat's Dec 15 hand check; after INT-076. Done Dec 15 on local checks | — |
| 52 | INT-070 Final checks just before sending | C | P0: repeat the checks and bind the exact payload before the first request. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Folded into INT-066 on Dec 15 ("Yes, that order") | — |
| 53 | INT-071 Bulk errors and retry on the Jobs page | U | P1: Bulk jobs have no errors or retry in the window. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 16 on local checks | — |
| 54 | INT-072 Quick Load follows workspace changes made while it is busy | U | P1: changes during a step are dropped. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 16 on local checks | — |
| 55 | INT-073 Windows layout checks at supported sizes | U | P2: the ignored geometry warning must not hide clipping. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 16 on local checks | — |
| 56 | INT-074 Visual refinements before the MVP design freeze | U | P2: titles, numbers, secondary text, Quick Load approval layout. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 16 on local checks | — |
| 57 | INT-075 Grid density preference | U | P2: compact or comfortable grids. From the Dec 15 outside review of 19b96a9 (docs/delivery/review-2026-12-15-execution.md); after the existing set, as Venkat asked. Done Dec 16 on local checks | — |
| 58 | INT-078 Map loads an object's fields itself | U | P1: Map showed no fields for a verified environment and said to sign in. From Venkat's Dec 16 hand check ("Yes, add both"); after INT-075. Done Dec 16 on local checks | — |
| 59 | INT-079 Continue to Map from Prepare | U | P1: no step on from Prepare to Map. From Venkat's Dec 16 hand check ("Yes, add both"); after INT-078. Done Dec 16 on local checks | — |

## 4. Blockers and open decisions, by when they bite

| Needed by | Item | Owner | Recommendation |
|---|---|---|---|
| Before #1 | Approve this order | Venkat | — |
| Before #1 | ain-kit v0.2.0 finished and the starter refreshed (other thread) | Claude | In progress |
| #2, #8, 0.1.0 gate | Proof on Windows x64 and macOS arm64: the cloud is Linux only | Venkat | Decide at INT-002: a private GitHub repo with Actions runners (needs his yes to create and push), or a short script he runs on his Mac and a Windows machine. Until then the gate runs on Linux and the intent records the other OSs as pending |
| #3, #31, #42, #49 | Live Developer Edition or scratch org runs and `sf` CLI on his machine | Venkat | Each spike's cloud part is done first, so his part is a short scripted run |
| 0.1.0 gate | DEC-02 Python version, DEC-03 Qt modules and bundling | Venkat | Answered by INT-002 evidence |
| #18 onward | Mockups 01 to 10 do not exist | Claude drafts, Venkat approves | Draft 01 to 03 while slice 1 is built |
| #22 (before 0.3.0) | DEC-14 keep or strike B1 to B5 | Venkat | Decided Dec 14: kept as written; B3 and B4 in the MVP, B1, B2, B5 in V1 |
| #28 | DEC-12 unresolved owners | Venkat | Decided Dec 14: block by default, optional plan default owner or queue |
| #31 | DEC-05 OAuth registration per client | Venkat | Decided Dec 14: ECA PKCE main, delegated `sf` fallback, JWT for CI only |
| #37 | DEC-10 router thresholds, DEC-13 budget thresholds | Venkat | Start with ~2,000 records; warn below 20%, block below 5% |
| #38 | DEC-04 encryption at rest | Venkat | §13.1 layering; or confirm the §18.2 interim rule for the MVP |
| V1 only | DEC-06 headless writes, DEC-15 device flow and client credentials | Venkat | Not needed for the MVP |

## 5. Build environment (Phase 2)

- Cloud workspace: uv 0.11 is installed and can fetch CPython 3.14; PyPI is reachable. No MCP connector or extra skill is needed to build.
- Repo snapshot with `.git` kept under `/mnt/project-files/dataloaderpp/repo/`, plus a zip per closed intent. Nothing pushed to GitHub unless Venkat asks.
- Rules: Python 3.14 and uv standards (his reference zip), test-first per STD-04 with the red run saved, synthetic data only, no live Salesforce calls from the cloud, no Chinese-origin models.
- What the cloud cannot prove: native Windows and macOS behavior, packaged apps on a real display, live org runs. Those are Venkat's short runs in the S lane.

## 6. Effort

Unchanged from spec §18.2: about 49 intents, 135 to 180 hours of supervised build time, 9 to 12 weeks part-time. The CLI-first order does not change the total; it moves usable output earlier (slice 1 at #15, slice 2 at #29, slice 3 at #42) and moves mockup work later.
