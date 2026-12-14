# Architecture

Living document. Update it in the same commit as any new module, layer rule or dependency. Requirements live in [SPEC.md](SPEC.md); this file says where they are built. Versions are pinned only in `pyproject.toml` and `uv.lock`, never here.

## 1. Shape

Two clients, one set of application services. The desktop UI (PySide6) and the CLI (`dlpp`) call the same commands; neither has a rule or a bypass the other lacks (SPEC CLI-01, §4.1).

```mermaid
flowchart TD
    UI["ui/ (PySide6 views, models, workers)"] --> APP
    CLI["cli/ (dlpp, no PySide6)"] --> APP
    APP["application/ (commands, workflows, plans, approvals, router, advisor)"] --> ENG
    APP --> CORE
    ENG["engines/ (profiling, transform, privacy, mapping, validation, reconciliation)"] --> CORE
    APP --> PORTS["ports (interfaces in core/)"]
    CONN["connectors/salesforce/ (auth, schema, adapters, serialization)"] -.implements.-> PORTS
    INFRA["infrastructure/ (keyring, workspace, SQLite, artifact store, registry)"] -.implements.-> PORTS
    CORE["core/ (contracts, typed errors, policy, lineage, redaction)"]
```

## 2. Layers and allowed imports

Enforced by import-linter (`.importlinter`, added in INT-001, one forbidden contract per row below). A violation fails the gate. External packages a layer may not use are listed by top-level name; `core` also forbids Polars, DuckDB and keyring, and `ui` is checked for direct imports only, since it reaches the composition root.

| Layer | May import | Must not import |
|---|---|---|
| `core` | standard library, Pydantic | everything else in the package; PySide6; HTTPX |
| `engines` | `core`, Polars, DuckDB | `application`, `connectors`, `infrastructure`, `ui`, `cli`, PySide6, HTTPX |
| `application` | `core`, `engines`, ports defined in `core` | `connectors`, `infrastructure` (wired at the composition root), `ui`, `cli`, PySide6, HTTPX |
| `connectors.salesforce` | `core`, HTTPX | `application`, `engines`, `ui`, `cli`, PySide6 |
| `infrastructure` | `core`, keyring, SQLite, DuckDB, `cryptography`, `tomllib`, tomli-w, platformdirs (ADR-0017) | `application`, `engines`, `ui`, `cli`, PySide6 |
| `cli` | `application`, `core`, composition root | PySide6, `ui` |
| `ui` | `application`, `core`, composition root, PySide6 | `connectors`, `infrastructure` directly |

The composition root (`src/dataloaderpp/bootstrap.py`) is the only place that builds concrete connectors and infrastructure and hands them to application services.

## 3. Modules

| Module | Responsibility | SPEC | First intent |
|---|---|---|---|
| `core/models.py`, `core/errors.py` | Dataset, artifact, plan (with `plan_hash`), job (with the §11.2 state table) and approval models, frozen Pydantic v2; typed errors with stable codes; built in INT-005. Lineage models come with import (INT-010); exit codes map from error codes in the CLI (INT-008) | §5, §11.2 | INT-005 |
| `core/preferences.py` | The `preferences.toml` schema: allowlisted tables (appearance, grid, import defaults, Qt window state, CLI defaults), enums, bounded numbers and base64 blobs only, no safety setting; `resolve_setting` applies option, then `DLPP_*` variable, then file, then default; built in INT-008 | STO-02–04 | INT-008 |
| `core/registry.py` | Client, org family, environment and recent-entry models, display names checked against secret patterns and control characters, name keys (casefold, collapsed spaces), the `RegistryRepository` port and its typed errors; built in INT-006 | ENV-01, ENV-02, ENV-10, STO-08 | INT-006 |
| `core/workspace.py` | Workspace and workspace-state models, retention, location, volume status and warning enums, the `WorkspaceIndex`, `WorkspaceStore` and `VolumeProbe` ports and typed errors (another client's workspace is refused like a missing one); built in INT-007 | ENV-09, STO-06, STO-09, ENC-01 | INT-007 |
| `core/imports.py` | CSV import options, rejected lines (number and reason code only), parsed result, import record and the `ImportStore` port; typed errors for malformed, wrong encoding, empty and reserved column; built in INT-009 | EXP-01, ENC-06 | INT-009 |
| `core/imports.py` (XLSX) | XLSX options (sheet by name or number, header), `SheetInfo`, parsed result and import record; size limits `MAX_XLSX_UNCOMPRESSED` and `MAX_XLSX_ENTRIES`; typed errors for invalid file, too large, missing sheet, empty sheet and reserved column; built in INT-010 | EXP-01, ENC-06 | INT-010 |
| `core/imports.py` (delimiter guess, Parquet) | `DelimiterGuess` (delimiter, consistent, records checked), the candidate order and sample limits; Parquet result and import record, `MAX_PARQUET_UNCOMPRESSED`; typed errors for invalid file, too large, unsupported column (positions only) and reserved column; built in INT-051 | EXP-01, EXP-07, ENC-06 | INT-051 |
| `core/profiling.py` | Profile options, inferred types, flags, exact or sampled method, column and dataset profiles, the `ProfileStore` port and `ProfileNotATableError`; built in INT-011 | EXP-03–06, §14 | INT-011 |
| `core/transforms.py` | The 23 transform operations as typed commands (discriminated on `op`, each `version: 1`), the error strategy `block`, `quarantine` or `skip`, run counts, the state record (operation hash, no parameters), the `TransformStore` port and ten errors that hold no values; built in INT-015; `deduplicate_exact` (keys or whole row, survivor rule, conflict strategy `block`, `quarantine` or `keep_survivor`), the `rows_deduplicated` count and `transform_duplicate_conflict` added in INT-017; `null_columns` and `exclude_from_payload` added in INT-019 | PREP-01–05, §7.1, §7.2 | INT-015 |
| `core/redaction.py` | Redacting JSON log formatter and handler, deny by type: only numbers, booleans, enums, own IDs and `Safe` strings pass, all scrubbed of registered secrets and patterns; exceptions show type, code and frames only; built in INT-005 with the planted-value canary | §13, CLI-08 | INT-005 |
| `infrastructure/locations.py` | The platform user data and config folders via platformdirs, or `DLPP_DATA_DIR` when set; built in INT-006 | §5.4 | INT-006 |
| `infrastructure/registry` | `SqliteRegistry`: `registry.sqlite` in the data folder (owner-only), numbered migrations, STRICT tables for clients, org families, environments and client-scoped recents; unique active sibling names and one active production per family enforced by indexes; no delete (archive only, triggers refuse DELETE); bindings and history come later; built in INT-006 | ENV-01, ENV-02, ENV-10, STO-05, STO-08, §5.1.1 | INT-006 |
| `core/recipes.py` | Recipes (INT-016): a versioned list of 1 to 200 steps, each one INT-015 operation written flat with a slug `id`; JSON only (no includes, paths or expressions, unknown fields refused, at most 1 MiB); canonical hash; editing functions that return a new recipe; undo and redo history of up to 100 versions; the run record (hash and counts, no IDs or values); the `RecipeStore` port; five errors that hold no values | PREP-06, §7.2, CLI-09 | INT-016 |
| `core/exports.py` | Exports (INT-019): CSV or Parquet chosen by file name, the result and manifest (artifact ID and checksum, classification, columns written and left out, file checksum, UTC note, the `unmasked` warning), the state record with no path or values, the `ExportStore` port and five errors that hold no values | PREP-09, LDS-04, ENC-06 | INT-019 |
| `core/diffs.py` | Diffs (INT-050): `TableDiff` (rows in each table, matched, added and removed; columns added, removed and retyped; changed cells by column) and `ColumnChange`, the `DiffStore` port, `diff_not_a_table` and `diff_lineage` | CLI-02 | INT-050 |
| `core/mapping.py` | Mapping files (INT-026): one object and operation (insert, update, upsert, delete), entries filled from a column or a constant with optional clear intent and an optional parent key lookup (INT-028), excluded columns, the upsert key and stored fingerprints of the file's columns and the describe; JSON only, unknown keys and repeated keys refused, 1 MiB cap; canonical hash; §10 readiness states and their order | VAL-01, VAL-02, CLI-15, §10 | INT-026 |
| `core/preflight.py` | Preflight value checks (INT-027): the 21 row check codes (`datetime_ambiguous` and `datetime_nonexistent` added in INT-034, with the source time zone and date order in the options) and their readiness, row states (ready, warning, blocked), options with picklist values per record type and a default record type, per-check counts, the report whose readiness is the worst of the mapping check and the rows | VAL-03, VAL-05, VAL-07, LDS-10, §10 | INT-027 |
| `core/mapping_import.py` | Mapping import (INT-029): import options (mapping ID, object, operation, upsert key, `.sdl` direction), the 12 problem codes (a code and line number, never text), the Excel template headers and the header map (JSON, each header for one template header), the default mapping ID, one entry builder for both formats and the result with skipped rows; errors for missing headers, more than 2,000 entries and an existing output file | VAL-09, VAL-10, CLI-15 | INT-029 |
| `core/plans.py` | Plans and approvals (INT-033): the plan request (no artifact checksum: the service reads it), `freeze`, the confirmation phrase (the first 8 hash characters; for production the alias first) and how typed text is compared, the plan store protocol, and errors for a read-only environment, an unknown plan, another client's environment, a wrong confirmation, a changed plan, a non-table artifact and a stored plan that no longer matches its hash. `ExecutionPlan` gains the mapping hash and the translation table version, both in the hash | CLI-05, CLI-06, XREF-05, CON-04 | INT-033 |
| `core/routing.py` | API router and budget check (INT-035): `recommend` (Collections up to 2,000 records, Bulk 2.0 above, or the user's choice, with the reason, a one-line trade-off and `adapter_gaps`), `route_settings` (`route.` pairs, so the plan hash binds the adapter), `estimate_cost` (Collections requests by batch size; 16 requests per Bulk job and one batch per 10,000 records), `OrgLimits` and the `LimitsSource` port, `BudgetPolicy` (warn below 20% left, block below 5%), `check_budget` (one line per allocation plus Bulk 2.0's daily records and batches ceilings, "not checked" offline), `recheck_budget` (fresh read no older than 5 minutes) and the router and limits errors | §9.3, ADV-04, BUD-01–05, AC-29 | INT-035 |
| `core/load_settings.py` | Load settings (INT-034): assignment (none, active, a named `01Q` rule), the duplicate-rule header and its three options, `allOrNone`, insert nulls, the source time zone (IANA pattern), the date order, the Bulk delimiter and line ending, Collections batch size (1 to 200) and Bulk records and bytes per job (at most 100 MB). Every field goes into the plan as a `load.` pair, defaults included, and reads back strictly; plain-words summary lines; `Sforce-Auto-Assign` always sent and the duplicate-rule header when asked; Bulk 2.0 job properties (`assignmentRuleId` for Case and Lead); `adapter_gaps` for what Bulk 2.0 cannot honour; the serializers' errors, with field names and counts only | LDS-01, 02, 03, 04, 05, 08, 10, §9.3 | INT-034 |
| `core/lookups.py` | Lookup checks (INT-028): the 8 check codes and their readiness, the `RecordFinder` port (one bounded batch per call), batch limits (200 values, 8,000 characters), lookup errors and the report with rows by state and the number of queries sent | VAL-04, VAL-05, VAL-06 | INT-028 |
| `core/validation.py` | `check_file` for `dlpp validate` (INT-050): a file of a `FileKind` (recipe in 0.2.0, mapping in INT-026) against its contract; problems are locations and error types, never values | CLI-15 | INT-050 |
| `schemas/` | Published JSON Schemas generated from the models, shipped in the package; `recipe.schema.json` (INT-016), `mapping.schema.json` (INT-026); `python -m dataloaderpp.schemas` regenerates, a test fails when one is out of date | CLI-15 | INT-016 |
| `infrastructure/workspace` | `FileWorkspaceStore`: UUID-named owner-only folders (`clients/<client-uuid>/workspaces/<workspace-uuid>/`, `unassigned/workspaces/…`) under `DLPP_DATA_DIR` or the user data folder; each with its own `state.sqlite` (identity and artifact index, own migrations, no values), write-once `artifacts/<artifact-id>` checked by SHA-256, `tmp/` emptied on open, delete-on-close purge; an `imports` table from state migration 2 (INT-009) the `transforms` table from migration 3 (INT-015), recipe files in `recipes/<recipe-id>.json` and the `recipe_runs` table from migration 4 (INT-016), `rows_deduplicated` on both tables from migration 5 (INT-017), and the `exports` table from migration 6 (INT-019, IDs, format, counts and checksums, never the path), the `xlsx_imports` table from migration 7 (INT-010, sheet number, never its name), and the `parquet_imports` table from migration 8 (INT-051); one `data.duckdb` per workspace opened through `duckdb_store` with spill in `tmp/`, file access limited to the workspace's `artifacts/` and `tmp/` and configuration locked; built in INT-007. Schema 9 (INT-033) adds `plans` (the plan's own JSON and hash) and `approvals`, never deleted or updated; a plan whose JSON no longer gives its stored hash is refused | ENV-09, ENC-06, STO-06, STO-07, STO-09 | INT-007 |
| `infrastructure/volume.py` | ENC-01 probe: FileVault (`fdesetup isactive`) on macOS, the shell's BitLocker protection property on Windows, otherwise unknown; warn only in 0.1.0; built in INT-007 | ENC-01 | INT-007 |
| `infrastructure/secrets` | OS keyring access, per-client namespaces; no plaintext fallback | CON-03 | INT-020 |
| `engines/csv_import.py` | `parse_csv`: header read in Python, then DuckDB `read_csv` with explicit VARCHAR columns, strict mode and a rejects table; writes Parquet with the `__dlpp_row` lineage column; malformed lines refused by number, never by content; built in INT-009 | EXP-01, §5.2 | INT-009 |
| `engines/xlsx_import.py` | `read_sheets` and `parse_xlsx` with openpyxl read-only, saved values only and external links off: archive checked first (zip, entry count, declared size; an `.xls` header refused), every value written as text by fixed rules, the used block trimmed, Parquet with the `__dlpp_row` lineage column; `engines/_names.py` makes header names unique for CSV and XLSX; built in INT-010. `read_used_block` gives the same guarded read as text with the block's first sheet row, for mapping sheets (INT-029) | EXP-01, §5.2, T-06 | INT-010 |
| `engines/delimiter_guess.py` | `guess_delimiter`: the first 64 KiB decoded, at most 100 records split per candidate (comma, tab, semicolon, pipe, tilde, caret) with the chosen quote; first candidate that splits every record alike wins; returns the delimiter and counts only; built in INT-051 | EXP-01, CLI-08 | INT-051 |
| `engines/parquet_import.py` | `parse_parquet` with the workspace's locked DuckDB: declared uncompressed size from `parquet_metadata` checked first, decoded text size counted in a streaming pass, every column turned into text by fixed rules (binary and nested refused by position), written as Parquet with the `__dlpp_row` lineage column in file order; DuckDB error text never leaves; built in INT-051 | EXP-07, T-06 | INT-051 |
| `engines/profiling.py` | `profile_table` in the workspace DuckDB: exact row, null and blank counts in one scan; per-column types, distinct and duplicate counts, lengths, number and date summaries, top values (only when asked) and flags, exact or on a repeatable hash sample, labelled; built in INT-011 | EXP-03–06 | INT-011 |
| `engines/transforms.py` | `apply_operation` with Polars on Parquet in the workspace `tmp/`: lineage kept first, failing values found by comparing each value with its conversion, quarantine file with the failing column and a reason; zone names checked against Polars' own zone data; built in INT-015. Exact duplicates (INT-017): content compared exactly (dense rank of the row's values, no hash), window functions over the key pick each group's survivor with lineage as the last tie-break, conflicting rows go to quarantine with `__dlpp_duplicate_group`, never dropped. Leave-out-of-export marks (INT-019) live in each Parquet file's metadata under `dataloaderpp.exclude_from_payload` and follow renames, drops and copies into every later table, quarantine file and dry-run sample | PREP-01–03, PREP-05 | INT-015 |
| `engines/export.py` | `export_table` with Polars: leaves out the lineage column and marked columns, writes date-times in UTC (`YYYY-MM-DDTHH:MM:SS.sssZ`) and dates as `YYYY-MM-DD`, CSV in UTF-8 with no BOM, minimal quoting and `\n`, Parquet with native types; writes a temporary file and renames it into place; built in INT-019 | PREP-09, LDS-04 | INT-019 |
| `engines/diff.py` | `diff_tables` with Polars (INT-050): rows matched by the lineage column, shared columns compared in text form with null equal to null, positional names so no column meets a join suffix; refuses missing, repeated or null lineage | CLI-02 | INT-050 |
| `engines/recipes.py` | `apply_recipe`: runs a recipe's steps in order with the INT-015 engine (INT-017 dedup steps included) in a scratch folder, keeping each step's result and quarantine file; the first failing step stops it with its position and own error code; a first-rows sample for dry runs; built in INT-016 | PREP-06, §7.2 | INT-016 |
| `engines/mapping.py` | `suggest_mapping`: one target per column by API name, label, alias, then type-aware similarity (0.8 on normalized names), only fields the operation can write, best pairs first, never a target twice. `check_mapping`: every finding with its readiness (blocked, unknown, warning) against describe and the file's columns; reads names and types, never values | VAL-01, VAL-02, VAL-06 | INT-026 |
| `engines/preflight.py` | `run_preflight`: runs the mapping check, then tests every mapped value column at a time with Polars (required, keys and duplicates, Id format, length, numbers, dates, date-times, checkboxes, picklists, multi-selects, dependent picklists, record types); writes row diagnostics (row, field, code; no values) and the ready table of rows with no blocking finding, payload marks kept. Since INT-034 dates and date-times use `engines/load_values.py`, so a chosen source zone and date order apply | VAL-03, VAL-05, VAL-07, LDS-10 | INT-027 |
| `engines/lookups.py` | `check_lookups`: every mapped reference value checked against the target, as a record ID (parent picked by prefix) or a parent key named by the entry's `lookup`; distinct values asked once in sorted batches; not found, ambiguous and refused handled per value; writes row diagnostics (no values) and a resolved table of target IDs | VAL-04, VAL-05 | INT-028 |
| `engines/sdl_import.py` | `parse_sdl`: Data Loader `.sdl` files in either direction (Java properties lines read strictly: comments, escapes, first unescaped `=` then `:`, quoted constants to several fields), `Relationship:Field` and `Object:Relationship.Field` targets to lookups through the describe; unreadable lines reported by code and line, never guessed | VAL-09 | INT-029 |
| `engines/mapping_sheet.py` | `read_mapping_sheet`: an Excel mapping sheet with the template headers or a header map, through INT-010's guarded reader; rows for other objects skipped and counted, blank rows ignored, each problem row reported with the row number Excel shows | VAL-10 | INT-029 |
| `engines/load_values.py` | The date and time rules shared by preflight and the serializers (INT-034): ISO dates always, day-first or month-first only when chosen; date-times with a zone to UTC `yyyy-MM-ddTHH:mm:ss.SSSZ`; times without one read in the source zone, with DST gaps and repeats flagged; zone names checked against Polars' bundled database (no `tzdata`); `as_text`, moved from preflight | LDS-04 | INT-034 |
| `engines/serialization.py` | `collections_batches` (JSON bodies up to the batch size, or delete IDs) and `bulk_parts` (UTF-8 CSV split by records and bytes per job), each with its lineage numbers (INT-034). Booleans, numbers, dates and date-times converted by field type; a parent key as `Relationship.Key` or a nested object; blanks are no change unless insert nulls is on and the entry is marked clear (JSON `null`, CSV `#N/A`). Refuses values that do not convert, are too long, are exactly `#N/A` on Bulk, blank keys, columns kept out of the payload, polymorphic parent keys on Bulk and rows bigger than a job | LDS-01 to 05, 08, 10 | INT-034 |
| `engines/mapping` | Suggestions, approved mappings, `.sdl` and Excel import | VAL-01, VAL-09, VAL-10 | INT-026 |
| `engines/validation` | Operation-aware preflight checks | VAL-02–07 | INT-027 |
| `engines/reconciliation` | Normalized job and record outcomes, error categories, retry sets | §11.3–11.4 | INT-040 |
| `application/environments` | `RegistryService` (INT-006): create, rename, search, list and archive clients, families and environments; archived parents take no children; production defaults to read-only; recents capped at 20 per scope, Remember recents off clears them; logs carry IDs and counts only. Scope checks and the binding lifecycle come with INT-013 | ENV-01–12, STO-08 | INT-006 |
| `application/workspaces` | `WorkspaceService` (INT-007): create (assigned or Unassigned, STO-09 warning for a chosen folder), list per active client, open (state checked against the index, `tmp/` emptied, recent recorded, ENC-01 warning), artifacts in and out, close with retention, archive, and assign of an Unassigned workspace to a client (INT-047, folder moved and rolled back on failure); every call names the active client | ENV-09, STO-06–09, ENC-01 | INT-007 |
| `application/imports` | `ImportService` (INT-009): copies the CSV into the workspace `tmp/`, parses it, stores the source bytes and the table as `RAW_RESTRICTED` artifacts (table's parent is the source), records options, checksum and counts in `state.sqlite`; logs IDs and counts only; `import_xlsx` and `list_sheets` (INT-010) do the same for one workbook sheet, recording its number; `import_parquet` and the static `guess_delimiter` (INT-051) | EXP-01, §5.2, ENC-06 | INT-009 |
| `application/profiling` | `ProfileService` (INT-011): profiles a table artifact from the import step or a transform (typed columns read as text, INT-015) and stores the profile as a `DERIVED_RESTRICTED` JSON artifact whose parent is the table; logs IDs and counts only | EXP-03–06, ENC-06 | INT-011 |
| `application/recipes` | `RecipeService` (INT-016): saves, lists and loads recipes in the workspace, runs one on a table as a single `DERIVED_RESTRICTED` table artifact (`recipe/1`, parent = input) plus one quarantine artifact per quarantining step, stores nothing when a step stops it, and dry-runs on the first 1,000 rows storing nothing; `skip` steps need explicit authorization; state and logs get IDs, the recipe hash and counts | PREP-06, AC-02, ENC-06 | INT-016 |
| `application/exports` | `ExportService` (INT-019): exports a table artifact from a workspace to a file the user names, refusing archived workspaces and non-tables, writes `<file>.manifest.json` beside it, records the export in state and logs IDs, format and counts, never the path | PREP-09, AC-02, ENC-06 | INT-019 |
| `application/diffs` | `DiffService.compare` (INT-050): reads two tables through the workspace service (checksums checked), compares copies in `tmp/`, stores nothing and logs IDs and counts | CLI-02, ENC-06 | INT-050 |
| `application/transforms` | `TransformService` (INT-015): applies one operation to an import or transform table and stores a `DERIVED_RESTRICTED` table artifact (parent = input) and, when rows were quarantined, a quarantine artifact; `skip` needs explicit authorization; state and logs get IDs, the operation name, a hash and counts | PREP-01–05, ENC-06 | INT-015 |
| `application/plans` | `PlanService` (INT-033): `create` freezes a request with the artifact checksum read from the workspace; `show` gives the plan, its approvals and the confirmation phrase; `approve` records an approval only for the typed phrase, in the app or a terminal; `require_approved` is the gate every write path calls before submitting: it rebuilds the hash from what is current (any change is `plan_changed`), re-checks that the environment, its family and client are active and the environment read-write, and needs an approval covering the exact hash | CLI-05, CLI-06, XREF-05, CON-04, §11.2, AC-11, AC-24 | INT-033 |
| `application/routing` | `RoutingService` (INT-035): `assess` picks the API, estimates the cost and checks the budget, reading `/limits` through the `LimitsSource` port when connected (offline, nothing is checked); `require_within_budget` refuses a blocked plan; `recheck` reads `/limits` afresh at submit and stops the run when the allocation dropped below the block line; logs carry the adapter, counts and states only | §9.3, ADV-04, BUD-01–05, AC-29 | INT-035 |
| `application/schema` | `SchemaService` (INT-024): global describe, object describe and record-type picklists cache-first, fetched on a miss, a damaged entry or a refresh; dependent values and VAL-06 warnings; refuses an API version below 60.0; logs carry counts and the API version only | §9.2, VAL-06 | INT-024 |
| `application/advisor` | Load Advisor: composes router, preflight, translation and budget; read-only | ADV-01–11 | INT-041 |
| `application/jobs` | Job journal and state machine, recovery | §11.2 | INT-036 |
| `connectors/salesforce/auth` | Delegated `sf` CLI tokens, ECA PKCE, verification; later JWT (and device flow, client credentials if adopted) | CON-01–13 | INT-021 |
| `core/schema.py` | Schema contracts (INT-024): object, field, record type and picklist models with unknown access kept as `None`; `ApiVersion`, `choose_api_version` (60.0 floor); `decode_valid_for` and `dependent_values` (picklist and checkbox controllers, per record type); `unknown_metadata` (VAL-06 warnings); `SchemaSource` and `SchemaCache` ports and typed errors that quote no name or value | §9.2, VAL-06 | INT-024 |
| `connectors/salesforce/schema` | Describe and UI API parsing (32 MiB cap, unknown keys ignored, errors never quote the body) and `DescribeClient` over a GET-only `HttpGet` port that the sign-in intents supply; names and record type IDs checked before they reach a path; built in INT-024 | §9.2 | INT-024 |
| `connectors/salesforce/lookups.py` | `SoqlRecordFinder`: `SELECT Id, key FROM object WHERE key IN (...)` over the GET-only transport, names pattern-checked and values escaped, pages followed only on the same query path, refusals mapped to typed errors without the body | VAL-04 | INT-028 |
| `connectors/salesforce/limits.py` | `LimitsClient`: `/services/data/vNN.0/limits/` over the GET-only transport (API 60.0 or later); `parse_limits` keeps the four allocations the budget reads, ignores the rest, leaves a missing one out, caps the answer at 1 MiB and refuses anything malformed without quoting it; 401 and 403 are access denied, other failures a fetch error | BUD-01 | INT-035 |
| `connectors/salesforce/adapters` | REST query, Collections, Bulk 2.0 ingest and query (MVP); Composite, Graph later | §9.3, §9.6 | INT-037 |
| `connectors/salesforce/serialization` | Moved to `engines/serialization.py` in INT-034: connectors may not import engines, and serializing is data shaping on Polars tables. The adapters take its bytes and headers | LDS-03, 04, 08 | INT-034 |
| `cli` | `dlpp` commands; `main()` maps every outcome to an ADR-0020 exit code, refuses secret-looking arguments and picks text or JSON by STO-04 (`--json`/`--text`, `DLPP_CLI_OUTPUT`, `preferences.toml`); Typer app and global options built in INT-008, real commands from INT-047 and INT-050 | CLI-01–09 | INT-008 |
| `cli/commands` | `dlpp client`, `dlpp env` and `dlpp workspace` (INT-047): records named by ID or exact active name, typed confirmation or `--yes` for archive, workspace scope given by `--client` or `--unassigned`; every rule stays in the services (CLI-01). The offline commands (INT-050): `dlpp import`, `profile`, `recipe run`, `validate`, `diff` and `export`, each with `--workspace` and one scope, one registry connection through `bootstrap.offline_services`, and counts, IDs and column names on the terminal, never values. `dlpp mapping import` (INT-029) writes a mapping file only to a new `--out` file and prints counts and problem codes with line numbers | CLI-01, CLI-02, CLI-07, CLI-08, CLI-11–13, CLI-15, ENV-01, ENV-02, ENV-06, ENV-09, ENV-10, STO-09 | INT-047 |
| `infrastructure/schema_cache` | `FileSchemaCache` (INT-024): `cache/schema/env_<id>/<org id>-v<NN>/<hash>.json` in the data folder (Venkat's pick, Dec 13), owner-only, written by temp file and replace, links refused, oversized or unreadable entries treated as missing; `locations.schema_cache_dir` gives the folder | §9.2, STO-01 | INT-024 |
| `infrastructure/preferences` | `PreferencesStore`: reads `preferences.toml` with `tomllib`, writes it atomically with owner-only permissions, sets a corrupt or invalid file aside as `.bak-<UTC time>` with a notice, resets by deleting the file alone; `DLPP_DATA_DIR` or the platform user config folder; built in INT-008 | STO-02, STO-03 | INT-008 |
| `bootstrap.py` | Composition root; builds the CLI's preferences store (INT-008), opens the registry service (`registry_service`, INT-006) and the workspace services (`workspace_services`, INT-007) and the import, profile and transform services (`import_service`, INT-009; `profile_service`, INT-011; `transform_service`, INT-015; `recipe_service`, INT-016) | ARCHITECTURE §2 | INT-008 |
| `ui` | Shell, Environment Manager dock, grid, screens, Quick Load | §3 | INT-012 |
| `tests/gui/harness` (test code, not shipped) | GUI test harness built in INT-048: `FakeTransport` (GET only, refusals fail the test at teardown), `FakeServices` (the composition root's services over a throwaway data folder), accessibility checks (`unnamed_widgets`, `tab_stops`, `unreachable_by_tab` by Qt's screen-reader names) and screenshot comparison (`render`, `compare`, `assert_matches_baseline` against reviewed baselines in `tests/gui/baselines/`, Linux offscreen only); models are checked with pytest-qt's `qtmodeltester` | GUI-01–03, GUI-05, GUI-06, GUI-08 | INT-048 |

## 4. Data model

Each kind of state has one store (SPEC §5.4, STO-01, ADR-0017). The client estate registry, the workspace index and client-scoped recents live in the app-level `registry.sqlite` in the platform user data folder (STO-05, STO-08). Each workspace keeps its metadata, artifact index, lineage, job journal and audit events in its own `state.sqlite` (STO-06), its working tables in one `data.duckdb` with spill files in its `tmp/` folder (STO-07), and its immutable artifacts in `artifacts/`. Global UI preferences live in `preferences.toml` in the platform user config folder and never hold paths, names, IDs, URLs, secrets or record values (STO-02, STO-03). Secrets live only in the OS keyring. Neither SQLite store holds record values or secrets (ENC-06). Record data lives only in the client-scoped workspace folder (`data.duckdb`, `tmp/`, `artifacts/`).

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : has
    ORG_FAMILY ||--o{ ENVIRONMENT : has
    ENVIRONMENT ||--o{ ORG_BINDING : "verified as (versioned)"
    ENVIRONMENT ||--o{ CREDENTIAL_PROFILE : "signs in with"
    CLIENT ||--o{ WORKSPACE : owns
    WORKSPACE ||--o{ ARTIFACT : holds
    WORKSPACE ||--o{ PLAN : drafts
    PLAN ||--o| APPROVAL : "approved by (plan hash)"
    PLAN ||--o{ JOB : runs
    JOB ||--o{ JOB_EVENT : journals
    PLAN }o--o{ TRANSLATION_TABLE : "binds version of"
```

Key rules: IDs are UUIDs, never names or tree paths (ENV-05). `CREDENTIAL_PROFILE.auth_method` is one of the values in SPEC §5.1.1 and stores only a keyring reference, never a secret. `APPROVAL` stores the plan hash it approves; any change to artifact, mapping, settings, translation table or binding changes the hash and voids it.

## 5. Write path

```mermaid
sequenceDiagram
    participant U as UI or CLI
    participant P as application/plans
    participant R as application/routing
    participant A as connectors/auth
    participant S as connectors/adapters
    U->>P: freeze plan (artifact, mapping, settings, xref version, binding)
    P->>R: recommend API, estimate budget
    U->>P: approve (human, typed confirmation in CLI)
    P->>A: verify org ID and user against binding
    A-->>P: verified or mismatch (blocks)
    P->>R: re-read /limits (BUD-05)
    P->>S: submit plan bytes only
    S-->>P: results, journaled
```

## 6. Tech stack

| Library | Role | Allowed layer | License | ADR |
|---|---|---|---|---|
| Python 3.14 | Runtime | all | PSF | SPEC STD-01 |
| uv | Environments, lock, run | tooling | Apache-2.0 / MIT | SPEC STD-02 |
| PySide6 (Qt for Python) | Desktop UI; installed only through the `gui` extra, so the CLI installs without it (CLI-16) | `ui` | LGPLv3 (review obligations, SPEC §17) | ADR-0001, ADR-0019 |
| Polars | Columnar transforms, CSV/Parquet IO; a runtime dependency since INT-007 (Venkat, Dec 13, 2026); tables pass to DuckDB as Parquet files in the workspace, since in-memory exchange needs pyarrow | `engines`, `infrastructure` | MIT | — |
| DuckDB | SQL, joins, spill, encrypted databases; one `data.duckdb` per workspace (INT-007) | `engines`, `infrastructure` | MIT | ADR-0011, ADR-0017 |
| DuckDB console engine (V1) | Read-only SQL console: a locked-down DuckDB child process over a console snapshot, with external access off, file system disabled, extensions off and configuration locked (SQL-02–06, SPEC §6.1.2) | `infrastructure/console_engine`, with the console service in `application/query` | MIT | ADR-0018 |
| SQLite (stdlib) | App-level `registry.sqlite` (registry, workspace index, recents) and per-workspace `state.sqlite` (metadata, journal, audit) | `infrastructure` | Public domain | ADR-0008, ADR-0017 |
| `tomllib` (stdlib) | Reads `preferences.toml` (STO-02) | `infrastructure/preferences` | PSF | ADR-0017 |
| tomli-w | Writes `preferences.toml` atomically (STO-02) | `infrastructure/preferences` | MIT | ADR-0017 |
| platformdirs | Locates the platform user config, data and log folders (SPEC §5.4) | `infrastructure` | MIT | ADR-0017 |
| Pydantic v2 | Contracts, settings, file schemas | all but `ui` widgets | MIT | SPEC STD-05 |
| HTTPX | Salesforce HTTP | `connectors` | BSD-3 | ADR-0002 |
| keyring | OS secret store | `infrastructure` | MIT | ADR-0009 |
| cryptography | AES-GCM envelope, HMAC helpers | `infrastructure`, `engines/privacy` (V1) | Apache-2.0 / BSD | ADR-0011 |
| openpyxl | XLSX read (read-only mode) | `infrastructure` | MIT | — |
| RapidFuzz | Mapping suggestions | `engines/mapping` | MIT | — |
| Typer (Click bundled inside it; Rich) | CLI parsing; Venkat chose Typer over argparse on Dec 13, 2026 ("Use Typer") | `cli` | MIT (Rich MIT, shellingham ISC, annotated-doc MIT) | ADR-0020 |
| pytest, pytest-qt, Hypothesis | Tests; pytest-qt is test-only (Venkat, Dec 13, 2026: "Add both") and loads from `tests/conftest.py` only when PySide6 is installed, so the headless CLI job runs without it (INT-048) | tests | MIT / MPL-2.0 | — |
| QtTest `QAbstractItemModelTester` (ships with PySide6) | Checks every custom Qt model (GUI-03), through pytest-qt's `qtmodeltester` | tests | LGPLv3, as PySide6 | — |
| Screenshot comparison: Qt's own `QWidget.grab` and `QImage` with a per-pixel comparison in `tests/gui/harness/screenshots.py` (chosen in INT-048; no new library) | A few screenshot comparisons in light and dark themes (GUI-06) | tests | LGPLv3, as PySide6 | — |
| ruff, mypy, import-linter | Gates | tooling | MIT / BSD | — |
| PyInstaller | One-folder bundles with a windowed app and a console `dlpp` from one bundle (CLI-16; details TBC in the packaging spike) | packaging | GPL with bootloader exception | ADR-0019 |

A new runtime dependency needs a row here and a reason in the commit; a new layer permission needs an ADR. Licenses are to be confirmed in the release license review (RELEASE.md).
