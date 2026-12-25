# INT-007: Client-scoped workspace and artifact store

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** ENV-09, ENC-01, ENC-06, STO-01, STO-06, STO-07, STO-08, STO-09, §18.2
- **ADRs touched:** none (ADR-0011 interim storage rule and ADR-0017 storage split are followed as written)
- **Size:** two days part-time, in two commits: (1) workspace folders, `state.sqlite`, the artifact store, the workspace index and the service; (2) `data.duckdb` with its `tmp/` spill folder
- **Status:** done
- **Mockup:** none

## Why

Every import, transform and export writes into a workspace. This makes the place where record data lives: one folder per workspace, under its client, that no other client can reach, with plain state that never holds a record value.

## Scope

Part 1, folders, state and artifacts:

- `src/dataloaderpp/core/workspace.py`: frozen models `Workspace` (ID `ws_…`, client or Unassigned, display name, default or custom location, retention keep or delete-on-close, status, times), `WorkspaceState` (what `state.sqlite` says about itself: workspace ID, client ID, schema version), `VolumeStatus` (encrypted, not encrypted, unknown); the `WorkspaceIndex` and `WorkspaceStore` ports; typed errors `WorkspaceMismatchError`, `WorkspaceScopeError`, `WorkspaceVersionError`, `ArtifactNotFoundError`.
- `src/dataloaderpp/infrastructure/registry/`: migration 2 adds the workspace index table to `registry.sqlite` (ID, client, name, path, default or custom, retention, status); `SqliteRegistry` implements `WorkspaceIndex`.
- `src/dataloaderpp/infrastructure/workspace/`: the default layout `clients/<client-uuid>/workspaces/<workspace-uuid>/` and `unassigned/workspaces/<workspace-uuid>/` under the data folder, owner-only folders and files; each workspace's own `state.sqlite` with its own schema version and migrations, holding the workspace's identity and the artifact index (IDs, kinds, checksums, sizes, counts, classification, times); artifacts written once to `artifacts/<artifact-id>`, read-only afterwards, checksum verified on read; `tmp/` emptied on open (startup recovery).
- `src/dataloaderpp/infrastructure/volume.py`: the ENC-01 probe. macOS asks `fdesetup isactive`; Windows reads the volume's BitLocker protection property through the shell without admin rights; anything else, or any error, is unknown.
- `src/dataloaderpp/application/workspaces/`: `WorkspaceService`: create (assigned or Unassigned; a custom location returns the STO-09 warning), list for the active client only, open (verifies the folder's `state.sqlite` against the index, records a recent, returns the ENC-01 warning when the volume is not confirmed encrypted), add and list artifacts through an open workspace, close (delete-on-close removes artifacts and `tmp/`, keeps the index rows marked deleted), archive. Another client's workspace is refused by ID, never listed.
- `src/dataloaderpp/bootstrap.py`, `src/dataloaderpp/cli/exit_codes.py`: wiring and the new error codes.

Part 2, `data.duckdb`:

- `src/dataloaderpp/infrastructure/workspace/duckdb_store.py`: one `data.duckdb` per workspace, opened read-write only by the workspace service, `temp_directory` set to the workspace `tmp/`, configuration locked after setup so no later statement can attach another workspace's or client's database; orphaned spill files removed on open.
- DuckDB moves from the spike group to the runtime dependencies (needs Venkat's yes before it is added).

## Out of scope

- `dlpp workspace create|list|show|archive|assign` and moving an Unassigned workspace to a client (CLI-13, ENV-09 assignment): INT-047.
- Strict regulated mode, which blocks instead of warning on ENC-01, and any encryption of artifacts or `data.duckdb`: DEC-04 and INT-036.
- Imports, exports and lineage rows: INT-010 onward. The SQL console snapshots STO-07 mentions: V1 0.7.0 (0.6.0 before the Dec 25 release order).
- A client policy that turns recents off for one client: with the first policy work.

## Constraints

- `core` stays standard library and Pydantic only; only `infrastructure/workspace` opens `state.sqlite` or `data.duckdb`; `application` uses the ports (import-linter).
- `state.sqlite` never holds a record value, a secret, a SOQL or SQL literal or a file name chosen by a user (ENC-06); a test scans it after a session with planted values.
- Folder names never hold a client or workspace name (STO-09). Logs carry IDs and counts only.
- Tests never touch the real data folder (the session guard sets `DLPP_DATA_DIR`), and the volume probe is replaced by a fake in unit tests; one test runs the real probe and only checks that it answers.
- Tests that must not change: all of INT-001's, INT-002's, INT-003's, INT-005's, INT-006's and INT-008's. Assertions that may change, and why: `test_registry_store` gains migration 2, so its schema-version expectation reads `SCHEMA_VERSION`.

## Decisions made before starting

- Folder names use the hex UUID part of the client and workspace IDs.
- The workspace index lives in `registry.sqlite` (STO-08 recents point at its IDs); each `state.sqlite` repeats the workspace ID and client ID, and open refuses a folder whose state disagrees with the index (STO-06).
- An artifact file is named by its artifact ID, never by a user's file name; the original name is not stored in 0.1.0.
- Delete-on-close is a retention setting on the workspace, chosen at create, default keep.
- ENC-01 in 0.1.0 warns only; an unknown answer warns the same as not encrypted.
- Opening a workspace records a workspace recent for its client, or for Unassigned.

## Open questions

- [x] May DuckDB be added as a runtime dependency for part 2? Yes: Venkat, Dec 13, 2026, "Add both" (DuckDB and Polars).

## Files that change

- src/dataloaderpp/core/workspace.py
- src/dataloaderpp/infrastructure/registry/*
- src/dataloaderpp/infrastructure/workspace/*
- src/dataloaderpp/infrastructure/volume.py
- src/dataloaderpp/application/workspaces/*
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- pyproject.toml
- uv.lock
- tests/unit/test_core_workspace.py
- tests/unit/test_registry_store.py
- tests/unit/test_workspace_store.py
- tests/unit/test_workspace_service.py
- tests/unit/test_volume.py
- tests/unit/test_duckdb_store.py
- tests/unit/test_cli_exit_codes.py
- tests/security/test_state_has_no_values.py
- tests/security/test_workspace_isolation.py

## Departures

- Polars moved to the runtime dependencies with DuckDB, on the same answer ("Add both"); INT-009 onward use it.
- DuckDB can read and write files only inside the workspace's own `artifacts/` and `tmp/` (`allowed_directories`, then external access off and configuration locked). Polars and DuckDB hand tables to each other through Parquet files there, because in-memory exchange needs pyarrow, which is not a dependency.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_workspace.py | Models, IDs, retention, errors with codes | No module `core.workspace` |
| tests/unit/test_workspace_store.py | UUID layout, owner-only, state identity, artifact write-once and checksum, tmp emptied | No module `infrastructure.workspace` |
| tests/unit/test_workspace_service.py | Create, list per client, open verifies and records a recent, warnings, close with delete-on-close, archive | No module `application.workspaces` |
| tests/unit/test_volume.py | Probe answers per platform with fakes; errors give unknown | No module `infrastructure.volume` |
| tests/security/test_workspace_isolation.py | One client cannot list, open or read another's workspaces or artifacts | No module `application.workspaces` |
| tests/security/test_state_has_no_values.py | No planted value or secret pattern in `state.sqlite` after a session | No module `application.workspaces` |
| tests/unit/test_duckdb_store.py | One `data.duckdb`, spill in `tmp/`, attach of another database refused, orphans removed | No module `duckdb_store` (part 2) |

## Done when

- [x] Workspaces live in `clients/<client-uuid>/workspaces/<workspace-uuid>/` with owner-only permissions, under `DLPP_DATA_DIR` when set, and a custom location returns the STO-09 warning
- [x] Each workspace has its own `state.sqlite` with its own schema version, and open refuses a folder whose workspace ID or client disagrees with the index
- [x] One client cannot list, open or read another client's workspaces or artifacts (isolation test)
- [x] ENC-01 volume check warns when encryption is not confirmed; delete-on-close removes artifacts and `tmp/` on close
- [x] `state.sqlite` holds no planted value or secret pattern after a session
- [x] One `data.duckdb` per workspace with spill in its `tmp/`, no attach of another database, orphaned spill files removed on open (part 2)
- [x] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
