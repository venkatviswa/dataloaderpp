# INT-117: Take a saved mapping out of its workspace

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-09, VAL-10, QL-07, §10 mapping approval
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** done
- **Mockup:** none (one button, Export mapping…, beside Import and Save mapping, in the current look; screenshots in `evidence/screenshots/`)

## Why

Venkat, Dec 18: "Also we don't have a way to save mapping in our app. Do we?", then "Yes add this". Map saves numbered versions inside one workspace (Save mapping, Ctrl+S) and Open saved mapping reloads them, but a mapping can't leave its workspace: there is no export, so it can't be reused in a new workspace, shared or kept in git. The only way in from outside is Import (.sdl, Excel sheet or a mapping file).

## Scope

- Map: **Export mapping…** writes the open version as the app's own mapping file (`.mapping.json`, the format `dlpp mapping import` and `dlpp plan create --mapping` read) or as a Data Loader `.sdl`, with lookups by key written in `.sdl` relationship form. A mapping the `.sdl` format can't carry (constants with transforms, clear marks) says what it leaves out before writing.
- Map: **Open saved mapping** also lists the saved mappings of the client's other workspaces, grouped by workspace, and opens a copy as a new version here; it is checked against this workspace's table and target like any imported mapping.
- CLI: `dlpp mapping export <mapping-id> --workspace W --out FILE [--version N] [--format json|sdl] [ENVIRONMENT...] --client C` (shape settled while building, below).
- An exported file names no org, user or instance and holds no data values except constants the mapping already has.

## Out of scope

- Saved Quick Load templates per environment (QL-07 itself); this gives Quick Load a file to import, nothing more.
- Sharing across clients (a mapping stays inside its client, as workspaces do).

## Constraints

- No new library. Tests that must not change: `tests/security/`. Write-once rule for saved versions stays: an opened copy is a new version, never an overwrite.

## Decisions made while building

- The CLI takes the mapping ID as its argument and the workspace as `--workspace`, like the other workspace commands; `--version` defaults to the newest, and `--format` defaults to `sdl` when `--out` ends in `.sdl`. An environment is optional: given, the `.sdl` relationship names come from its saved fields.
- The `.sdl` file is written in the import direction (column on the left, field on the right) with Java properties escapes, so odd column names and any language survive the round trip. Without saved fields, a relationship name is guessed from the field (`Parent__c` to `Parent__r`, `AccountId` to `Account`) and the result says which were guessed.
- An `.sdl` file has no place for the upsert key, the description, a column's second field or a clear mark; those are listed before writing (the page asks, the CLI exits 1 and names them). A clear mark's line is still written.
- Export writes a saved version only; with unsaved changes the button says to save first.
- Other workspaces show in Open saved mapping as "From <workspace>: …" entries rather than a grouped menu, and open as an unsaved copy whose next save is a new version here.
- Import also reads a `.mapping.json` file and takes its object and operation; the button now reads Import.
- The `.sdl` import now joins a `\uXXXX` surrogate pair into one character, so an exported emoji reads back.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/application/mappings/service.py
- src/dataloaderpp/engines/sdl_export.py
- src/dataloaderpp/engines/sdl_import.py
- src/dataloaderpp/core/mapping.py
- src/dataloaderpp/application/mappings/__init__.py
- src/dataloaderpp/cli/commands/mapping.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**
- src/dataloaderpp/ui/help/*.md

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_mapping_export.py | A saved version exports as a mapping file that imports back to the same mapping | no export |
| tests/unit/test_mapping_export.py | `.sdl` export writes `source=Target` lines and `Account_Key=Account:DLPP_Key__c` for a lookup by key, and round-trips through the `.sdl` import | no export |
| tests/unit/test_mapping_export.py | What `.sdl` can't carry is named before writing | no export |
| tests/unit/test_mapping_from_workspace.py | Open saved mapping lists the client's other workspaces and opens a copy as a new version | own workspace only |
| tests/unit/test_mapping_export.py | An exported mapping names no org, user or instance | (guard) |
| tests/gui/test_map_export.py | Export mapping… writes the file the page names | no button |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
