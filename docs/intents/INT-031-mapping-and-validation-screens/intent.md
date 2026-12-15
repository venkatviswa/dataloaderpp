# INT-031: Mapping and Validation screens

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** VAL-01 (map columns to writable fields, suggestions by name, label, alias and similarity), VAL-02 (operation semantics, required values, clear intent, external IDs), VAL-03 (length, numbers, dates, Booleans, picklists, record types), VAL-04 (lookups checked against the target in bounded batches), VAL-05 (duplicate keys), VAL-06 (field access and unknown metadata), VAL-07 (readiness counts, row diagnostics, clean export), VAL-09 and VAL-10 (import `.sdl` and Excel from the window), XREF-03 (unresolved references block; default owner or exclusion, never a silent fallback), GUI-01, GUI-03, GUI-05; §10 "explicit exclusion of invalid rows with manifest and audit trail"
- **ADRs touched:** none
- **Size:** two to three days part-time; one commit for the code, one for the docs
- **Status:** done
- **Mockup:** docs/diagrams/mockups/06-mapping.md and 07-validation.md (approved by Venkat on Dec 14, as drawn)

## Why

The engines can suggest and check a mapping (INT-026), check values (INT-027), lookups (INT-028) and translated owners (INT-030), but only from the terminal, and a mapping lives in a loose file. A consultant needs to map a workspace table to an object in the window, review every suggestion, keep each saved mapping as a version, then see in one place which rows are ready, which warn and which are blocked and why, and act on them before planning a load.

## Scope

- `src/dataloaderpp/core/mapping_versions.py`: `MappingVersion` (mapping ID, version number, mapping hash, saved time, entry count); `MappingVersionNotFoundError`.
- `src/dataloaderpp/core/validation_runs.py`: `CheckGroup` (code, field, readiness, rows, plain-words title and explanation), `ValidationSummary` (table, mapping version, environment, checked time, rows by state, groups), `ExclusionManifest` (lineage numbers, the checks they were excluded for, mapping hash, time; never a value), `explain(code, field, describe)` giving each check's words.
- `src/dataloaderpp/infrastructure/workspace/store.py`: `save_mapping_version`, `list_mapping_versions`, `load_mapping_version` (`mappings/<mapping_id>/v0001.json`, written once, never replaced) and `save_manifest` (`validation/<artifact_id>.manifest.json`).
- `src/dataloaderpp/application/mappings/service.py`: `MappingService`: `save` (a new version only when the content changed), `versions`, `load`, `mappings`, `suggest` (columns and describe through `suggest_mapping`), `check` (`check_mapping`), `import_sdl` and `import_sheet` (the INT-029 parsers; problems listed, nothing applied until saved).
- `src/dataloaderpp/application/validation/service.py`: `ValidationService.run`: the table against a saved mapping version and the object's describe: value checks (`run_preflight`), lookups when the window has a signed-in target (`check_lookups`), owner and record type translation when translation tables are loaded (`translate`, with the default owner if one is set); diagnostics are merged into one row state per row. `issue_rows` (the first rows of one check, with the key and the checked value, shown in the window only), `exclude` (rows of one check left out of the clean table, recorded in the run's manifest), `keep_clean` and `keep_issues` (new workspace tables, `validated/clean/1` and `validated/issues/1`, which the existing export then writes with its manifest).
- `src/dataloaderpp/application/transforms/service.py`: `is_table` also accepts the `validated/` tables.
- `src/dataloaderpp/bootstrap.py`: `ConnectedReads.records`, the read-only record finder (INT-028's `SoqlRecordFinder`) for lookups.
- `src/dataloaderpp/ui/mapping_view.py` (Qt-free): `MappingPresenter`: the table, object, operation and external ID choices; one row per source column with target, match, confidence and note; Auto-suggest fills rows as "Needs review" until each is accepted; constant rows; exclude and clear intent; the chips (mapped, need review, excluded, required); the details for the selected row (target field facts); Save mapping vN and the version history; Import `.sdl` and Import Excel.
- `src/dataloaderpp/ui/mapping_page.py`: the Map page as mockup 06.
- `src/dataloaderpp/ui/validation_view.py` (Qt-free): `ValidationPresenter`: the table and mapping version, the four tiles, issues by check, the selected check's explanation and rows (four at first, "Showing 4 of 22"), Exclude these rows, Fix in recipe, Keep and export clean rows, Export issue rows, translation tables and the default owner, and the "Go to load" button disabled while any row is blocked.
- `src/dataloaderpp/ui/validation_page.py`: the Validate page as mockup 07.
- `src/dataloaderpp/ui/shell.py`, `src/dataloaderpp/ui/app.py`: the two pages replace their placeholders and reach the target through the same per-environment session as the Query page.

## Out of scope

- A truncate step for "Fix in recipe": there is no truncate transform, and LDS-10 allows truncation only as an explicit recipe step. Fix in recipe opens Prepare on the table and column; adding a truncate step is a backlog item for Venkat.
- Mapping a source key to a named target record (an XREF override) in the window: overrides stay a file (`dlpp validate --kind xref-overrides`, INT-030); the window loads tables that already carry them.
- Building translation tables in the window: `dlpp xref build` makes them; the Validate page loads the folder it wrote.
- Storing the default owner in a plan: plans are made in INT-042 and INT-044; this page holds the setting for its own run and shows it.
- Validation rule, flow and trigger inventory (VAL-08, P2).
- "Go to load" opening a plan: it moves to the Jobs page placeholder until INT-042.

## Constraints

- No new library. Read-only: describe, lookups and translation tables only read.
- Values appear only in the window's own tables (the issue rows), never in a log, report, manifest, error or file name (§10, CLI-08).
- A suggestion is never applied without the person accepting it; read-only and formula fields are suggested for exclusion, never removed silently.
- Saved mapping versions are never overwritten or deleted.
- The ui layer reaches only presenters and ports (GUI-01); every interactive widget has an accessible name (GUI-05); custom models pass `QAbstractItemModelTester` (GUI-03).
- Tests that must not change: every existing test. Assertions that may change, and why: the shell tests that expect Map and Validate to be placeholders reading "Arrives in 0.3.0".

## Decisions made before starting

- The screens are built as drawn in mockups 06 and 07 (approved Dec 14).
- Unresolved owners block by default; a default owner (user or queue) is the only override, and it is named by the person (DEC-12, Dec 14).
- Validation runs on the computer against cached metadata and says plainly that it is not a Salesforce dry run (§10).

## Open questions

- [x] Fix in recipe for long text: should a truncate recipe step be added (LDS-10)? Deferred to Venkat in BACKLOG.md; the button reads Fix in Prepare and opens Prepare with a fix step on the column.

## Files that change

- src/dataloaderpp/core/mapping_versions.py
- src/dataloaderpp/core/validation_runs.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/application/mappings/*
- src/dataloaderpp/application/validation/*
- src/dataloaderpp/application/transforms/service.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/skins.py
- tests/unit/*
- tests/gui/*
- tests/integration/*
- tests/security/*

## Departures

- The Map page reads the environment's cached metadata only (`bootstrap.cached_schema`, a `CachedOnlySource` in `src/dataloaderpp/application/schema/service.py`, exported from `src/dataloaderpp/application/schema/__init__.py`, with `SchemaNotCachedError` in `src/dataloaderpp/core/schema.py` and its exit code in `src/dataloaderpp/cli/exit_codes.py`); it never signs in. An object that isn't cached asks for a sign-in on the Query or Connect screen first.
- The Validate page signs in only when "Look up parent keys in the org" is ticked; without it lookups stay unknown.
- "Fix in recipe" reads "Fix in Prepare" and opens Prepare with a fix step on the column (no truncate step, see Open questions).
- The rows of an issue show up to 200 in a scrolling table, not four.
- The chips are one counts line; constant rows and the owner translation panel with the default owner are not in the window yet (BACKLOG.md). The validation service already takes translation tables and a default owner.
- The registry's one SQLite connection is shared with the validation worker thread, under a lock (`check_same_thread=False`, `src/dataloaderpp/infrastructure/registry/store.py`), so checks run off the window's thread. The new error codes get exit codes in `src/dataloaderpp/cli/exit_codes.py`.
- Clean and issue tables are kept as `TableKind.CLEAN` and `TableKind.ISSUES` (`src/dataloaderpp/core/preview.py`, `src/dataloaderpp/application/preview/service.py`) and show on the Data page with their own labels (`src/dataloaderpp/ui/data_view.py`).
- The Mapping grid is a plain table widget, so there is no custom model for the model tester.
- `src/dataloaderpp/application/schema/service.py`: `CachedOnlySource`, the cache-only schema source for the window.
- `src/dataloaderpp/application/schema/__init__.py`: exports `CachedOnlySource`.
- `src/dataloaderpp/core/schema.py`: `SchemaNotCachedError` for an object never fetched.
- `src/dataloaderpp/cli/exit_codes.py`: exit codes for the five new error codes.
- `src/dataloaderpp/infrastructure/registry/store.py`: one lock so the validation worker can share the registry.
- `src/dataloaderpp/core/preview.py`: `TableKind.CLEAN` and `TableKind.ISSUES`.
- `src/dataloaderpp/application/preview/service.py`: lists kept clean and issue tables with their kind.
- `src/dataloaderpp/ui/data_view.py`: labels for clean and issue tables on the Data page.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_mapping_versions.py (in test_mapping_service.py) | save makes v1, same content again makes no new version, a change makes v2, v1 still loads, a saved file is never replaced | ImportError: no `application.mappings` |
| tests/unit/test_validation_service.py | value checks, lookups and translation merge into one state per row; counts match the tiles; exclude leaves rows out of the clean table and records them in the manifest; issue rows give the key and value; no value in the manifest or logs | ImportError: no `application.validation` |
| tests/unit/test_mapping_view.py | suggestions start as Needs review and count in the chip; accept, change target, constant, exclude, clear; Save is refused while a row needs review; chips and details words | ImportError: no `ui.mapping_view` |
| tests/unit/test_validation_view.py | tiles, issues by check in order (blocked first, then warnings, then unknown), "Showing 4 of 22", Go to load disabled while blocked, default owner words | ImportError: no `ui.validation_view` |
| tests/unit/test_mapping_service.py | save, versions, load, columns without app columns, suggest, check, `.sdl` and Excel import | ImportError: no `application.mappings` |
| tests/unit/test_validation_view.py | also: Fix in Prepare names the table and column | ImportError |
| tests/unit/test_registry_store.py | a background job reads and writes while the window's thread does | `sqlite3.ProgrammingError` (objects created in another thread) |
| tests/gui/test_mapping_page.py, tests/gui/test_validation_page.py | the pages through real widgets: grid columns, Auto-suggest, Save waits for review, field facts, import errors, tiles, issues, rows, Fix in Prepare, exclude and put back, export, a failed run worded; no fixed waits | ImportError |
| tests/gui/test_shell_map_validate.py | Map and Validate replace their placeholders; Fix in Prepare opens Prepare | ImportError |

## Done when

- [x] A table maps to an object in the Map page, every suggestion needs an accept, and Save keeps v1, v2 in the history.
- [x] The Validate page shows the four tiles and the issues by check for a saved mapping, with lookups when signed in (owner translation runs in the validation service; its window panel is in BACKLOG.md).
- [x] Exclude these rows, Keep clean rows and Export issue rows work, and the manifest holds no value.
- [x] Screenshots of both pages in the four skins at 1,440 × 900.
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`).
