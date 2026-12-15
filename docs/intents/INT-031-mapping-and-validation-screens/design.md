# INT-031 design

## Problem

Map a workspace table to an object, keep each mapping as a version, and check every row against it in the window, without a sign-in for anything that doesn't need one, and without freezing the window while a large table is checked.

## Options considered

| Option | For | Against |
|---|---|---|
| Map and validate over the Query page's live session | One session per environment | Opening the Map page would sign in; nothing on it needs the network |
| Read the cached metadata for Map, sign in only for lookups in Validate (chosen) | No request until the person asks for lookups; works offline | An object never described asks for a sign-in elsewhere first |
| Run checks on the window's thread, like Prepare | No threading in the registry | A large table or the signed-in lookups freeze the window |
| Run checks on a worker, with the registry connection shared under a lock (chosen) | The window stays usable; one small change in the store | Every registry use now takes a lock (cheap, uncontended) |

## Chosen approach

- `ui/mapping_view.py` and `ui/validation_view.py` hold every rule and word; the pages only show them (GUI-01).
- The target port `TargetPort = Callable[[environment_id, sign_in], TargetSession | None]`: offline it returns the cached schema (`bootstrap.cached_schema`); with `sign_in` it opens the saved sign-in (`open_connected_reads`) and returns its schema and the read-only record finder. None means the environment was never bound.
- Mapping versions are written once under the workspace (`mappings/<id>/v0001.json`); Save makes a new version only when the content changed, and stays off while a suggestion waits for review.
- A validation run reads the table on a worker thread and hands the result back by a queued signal. `SqliteRegistry` opens its connection with `check_same_thread=False` and holds an `RLock` for every statement and transaction.
- Fix in Prepare reuses the shell's `_prepare_requested("fix", table, column)`, the same path as the Data page's Add fix step.

## Interfaces

- `MappingService.columns(workspace_id, artifact_id, *, active_client) -> tuple[str, ...]`
- `MappingPresenter(mappings, tables, target)`, `ValidationPresenter(validation, mappings, tables, target, exports)`
- `MappingPage.message(str)`, `MappingPage.saved(str)`; `ValidationPage.message(str)`, `ValidationPage.fixRequested(str, str)`, `ValidationPage.tableKept()`
- `MainWindow(..., mapping=..., validation=...)`; `ui.app.target_connector(environ)`

## Risks and how the tests cover them

- A suggestion applied without review: `test_save_waits_until_every_suggestion_is_reviewed`, and the GUI save test.
- A sign-in from opening a page: the window test's target port returns None and the pages say so; offline runs never call the finder (`test_an_offline_run_fills_the_tiles_and_issues`).
- The registry used from two threads: `test_a_background_job_can_read_and_write_while_the_window_does`.
- Values leaking: issue rows only reach the window's table; the manifest test in `test_validation_service.py` checks no value is written.
