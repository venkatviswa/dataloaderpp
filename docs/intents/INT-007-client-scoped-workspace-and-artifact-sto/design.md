# INT-007 design

## Problem

Each workspace needs one place for record data that no other client's data can reach, with plain state that never holds a value (ENV-09, ENC-06, STO-06, STO-07, STO-09). Part 2 adds the DuckDB database and has to stop any SQL run against it from reading another workspace's files.

## Options considered

| Option | For | Against |
|---|---|---|
| Workspace index in `registry.sqlite`, identity repeated in each `state.sqlite` | Recents and listing need no folder walk; a moved or swapped folder is caught on open | Two places to keep in step (open checks them) |
| Index only in folders | One source | Listing walks the disk; no cheap per-client filter |
| DuckDB with `enable_external_access=false` in the connect config | One step | Blocks setting `temp_directory`, so spill would go to the system temp folder |
| DuckDB `allowed_directories` set after connect, then external access off, then configuration locked | Spill and Parquet stay inside the workspace; no later SET, ATTACH or LOAD can widen it | Three statements in a fixed order (tested) |

## Chosen approach

Index in the registry, identity repeated in `state.sqlite`, open refuses a disagreement. Folders named by the UUID part of the IDs, owner-only. Artifacts written once under their ID with a SHA-256 checked on write and read. `data.duckdb` opened through `duckdb_store.connect`: autoload and community or unsigned extensions off at start; then `allowed_directories` = the workspace's `artifacts/` and `tmp/`, external access off, configuration locked. `tmp/` is emptied after the database opens, so orphaned spill files go.

## Interfaces

- `core.workspace`: `Workspace`, `WorkspaceState`, `VolumeStatus`, `WorkspaceIndex`, `WorkspaceStore`, `VolumeProbe`, typed errors.
- `infrastructure.workspace.FileWorkspaceStore`: `create`, `open_state`, `recover`, `add_artifact`, `read_artifact`, `purge`, `reassign` (INT-047), `database(folder)` context manager yielding a locked `duckdb.DuckDBPyConnection`.
- `infrastructure.workspace.duckdb_store`: `DATA_FILE`, `connect(folder, *, tmp, readable)`, `remove(folder)`.
- `application.workspaces.WorkspaceService`: `create`, `list`, `get`, `open`, `add_artifact`, `artifacts`, `close`, `archive`, `assign`.

## Risks and how the tests cover them

- Another client's data read through SQL: `test_duckdb_store.py` attaches another client's `data.duckdb` directly and through `..`, and reads and copies outside the workspace; all refused. Every later SET and LOAD refused.
- Spill left on disk: spill goes to `tmp/`; orphan files removed on open; purge removes the database and spill.
- Values in state: `test_state_has_no_values.py` scans `state.sqlite` after a session with planted values.
- Cross-client listing or open: `test_workspace_isolation.py`.
