# INT-117: Take a saved mapping out of its workspace

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-09, VAL-10, QL-07, §10 mapping approval
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** planned (after Venkat's Dec 18 hand tests)
- **Mockup:** none expected (two buttons beside Save mapping and Open saved mapping, in the current look)

## Why

Venkat, Dec 18: "Also we don't have a way to save mapping in our app. Do we?", then "Yes add this". Map saves numbered versions inside one workspace (Save mapping, Ctrl+S) and Open saved mapping reloads them, but a mapping can't leave its workspace: there is no export, so it can't be reused in a new workspace, shared or kept in git. The only way in from outside is Import (.sdl, Excel sheet or a mapping file).

## Scope

- Map: **Export mapping…** writes the open version as the app's own mapping file (`.mapping.json`, the format `dlpp mapping import` and `dlpp plan create --mapping` read) or as a Data Loader `.sdl`, with lookups by key written in `.sdl` relationship form. A mapping the `.sdl` format can't carry (constants with transforms, clear marks) says what it leaves out before writing.
- Map: **Open saved mapping** also lists the saved mappings of the client's other workspaces, grouped by workspace, and opens a copy as a new version here; it is checked against this workspace's table and target like any imported mapping.
- CLI: `dlpp mapping export <workspace> <version> --out FILE [--format json|sdl] --client C`.
- An exported file names no org, user or instance and holds no data values except constants the mapping already has.

## Out of scope

- Saved Quick Load templates per environment (QL-07 itself); this gives Quick Load a file to import, nothing more.
- Sharing across clients (a mapping stays inside its client, as workspaces do).

## Constraints

- No new library. Tests that must not change: `tests/security/`. Write-once rule for saved versions stays: an opened copy is a new version, never an overwrite.

## Open questions

- None yet.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/application/mappings/service.py
- src/dataloaderpp/engines/sdl_export.py
- src/dataloaderpp/cli/commands/mapping.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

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

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
