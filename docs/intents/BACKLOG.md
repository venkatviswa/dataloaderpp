# Backlog

Parked ideas. No IDs, no estimates, no commitment. An idea leaves this file only when Venkat moves it into SPEC (with requirement IDs) and BUILD_PLAN (as an intent or a release scope line). Never build from this file.

| Idea | Why it might matter | Where it would land | Added |
|---|---|---|---|
| Load Advisor LLM follow-up layer: ask follow-up questions about the advice, answered from advisor findings and schema metadata only, never rows; opt-in per client; cannot act | Users ask "why" and "what if" after the rule-based answer | V2, SPEC ADV-10, ADR-0014 | Dec 9, 2026 |
| Shared Quick Load templates between team members, as exported versioned files | Teams repeat the same loads | V1.x | Dec 9, 2026 |
| Optional authorized sandbox inventory discovery | Saves manual registration of many sandboxes | Later, SPEC ENV-11 | Dec 9, 2026 |
| Auto-update channel for signed releases | Fewer manual upgrades | After V1, SPEC §17 | Dec 9, 2026 |
| Restore an archived client, org family or environment | Archive is one-way in INT-006; a mistaken archive needs a new entry | V1.x, SPEC ENV-02 | Dec 13, 2026 |
| Recovery check for an interrupted workspace assign | A crash between the folder move and the index write leaves the index on the old folder; open refuses, but nothing repairs it | With INT-012 or the first workspace repair tool | Dec 13, 2026 |
| `normalize_email` and derived expressions | §7.2 names `normalize_email`; INT-015 has `derive_copy` only, and INT-016 recipes use the INT-015 steps | A later prep intent | Dec 13, 2026 |
| Stream large CSV imports | INT-009 read the whole file into memory to hash and store it; INT-052 now hashes and stores it in pieces, but the parse still holds the whole table (see the out-of-core row) | With the performance fixtures (SPEC §14) | Dec 13, 2026 |
| Run transforms and recipe steps out of core | INT-052 removed the byte copies, but Polars still holds the whole table while it parses or runs steps: at 5M x 50 (2.8 GB CSV) import peaks at 10 GB and the recipe run is killed at 13.6 GB; at 1M x 300 (3.3 GB) import peaks at 11 GB and the recipe run is killed (INT-052 evidence/benchmarks.md, 15.7 GB machine) | A later performance intent, before files of this size are supported | Dec 14, 2026 |
| Memory limit for the workspace DuckDB | The CLI profile at 1M x 300 peaks at 10 GB against 2.6 GB for the engine on another table; the workspace connection sets no memory limit (default 80% of memory), so DuckDB may keep data cached instead of spilling to `tmp/` | Measure with the out-of-core work | Dec 14, 2026 |
| YAML recipe files | §7.2 shows recipes as YAML; INT-016 reads JSON only, because reading YAML at run time needs PyYAML as an app dependency, which is Venkat's call | When Venkat decides on PyYAML | Dec 13, 2026 |
| Invalidate previews, approvals and plans when a recipe changes | §7.2; INT-016 stores the recipe hash on each run for later intents to compare | With the first preview, approval or plan intent | Dec 13, 2026 |
| Survivor by source precedence and by manual choice | §7.1 names both; INT-017 offers first, last, latest or earliest by a column and most complete. Source precedence needs more than one source table (joins and appends, V1); manual choice belongs on the Prepare screen | V1 joins; INT-018 for manual choice | Dec 13, 2026 |
| Spreadsheet formula guard for CSV exports | A value starting with `=`, `+`, `-` or `@` can run as a formula when a CSV is opened in a spreadsheet; INT-019 writes values as they are because a loader needs them unchanged. An optional guard for files meant for people | V1, with the export options | Dec 13, 2026 |
| Export delimiter, line ending and Data Loader mapping file | LDS-08 asks for delimiter and line-ending choices, PREP-09 for a native Data Loader mapping export; INT-019 writes comma-separated UTF-8 with `\n` | INT-034 (mapping) and V1 | Dec 13, 2026 |
| List a workspace's artifacts from the CLI | INT-050's commands print the IDs they make, but there is no command to list the tables, profiles and quarantines already in a workspace (AC-39) | With INT-012 or the next CLI intent | Dec 13, 2026 |
| `dlpp recipe save` and running a saved recipe | INT-050 runs a recipe file each time; the INT-016 service can also save recipes in a workspace with undo history | When the Prepare screen (INT-018) saves recipes | Dec 13, 2026 |
| Count formula cells never calculated | INT-010 reads a formula as the value Excel last saved; a workbook made by a script may hold formulas with no saved value, which read as empty. Report how many such cells a sheet has | With profiling in the GUI (0.2.0 screens) | Dec 13, 2026 |
| Split one plan across several Bulk jobs | INT-038 sends one Bulk ingest job per plan and refuses an upload over 100 MB (LDS-05); bigger loads need several jobs, each journaled, with results joined for reconciliation | With INT-040 or V1 | Dec 14, 2026 |
| Old Excel `.xls` files | INT-010 refuses `.xls` (Excel 97-2003); reading it needs another library (xlrd). Users save as `.xlsx` for now | When asked for | Dec 13, 2026 |
| PricebookEntry translation | INT-030 translates price books and products but not PricebookEntry (Pricebook key + Product key + currency, §10.1); no MVP object (DEC-08) needs it | With OpportunityLineItem support (V1) | Dec 14, 2026 |
| Profile charts (histograms, missingness bars) | EXP-05 lists them; the grid and profile mockup draws none for 0.2.0, so INT-014 shows counts and shapes only | A later profile intent, before 1.0 | Dec 14, 2026 |
| Keep every saved version of a recipe | The store keeps one file per recipe, so Save on the Prepare screen replaces it; mockup 03 draws "Save as v4" | A later prep intent | Dec 14, 2026 |
| Save the Prepare screen's column sizes | The splitter between steps, preview and editor can be dragged but its sizes are not kept between sessions | With the next Prepare change | Dec 14, 2026 |
