# INT-006: Registry persistence

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** ENV-01, ENV-02, ENV-05, ENV-10, §5.1.1, STO-01, STO-05, STO-08, ENC-06
- **ADRs touched:** none (ADR-0008 client registry and ADR-0017 storage split are followed as written)
- **Size:** two days part-time, in two commits: (1) contracts and the SQLite store, (2) the registry service, recents rules and composition root
- **Status:** in progress
- **Mockup:** none

## Why

Every later command needs to know which client, org family and environment it works for, with one production per family enforced and nothing lost on archive. This is the store that `dlpp client` and `dlpp env` (INT-047) and the Environment Manager (INT-013) sit on.

## Scope

Part 1, contracts and store:

- `src/dataloaderpp/core/registry.py`: frozen models `Client`, `OrgFamily`, `Environment` and `RecentEntry`; enums `RegistryStatus` (active, archived), `ExpectedType` (production, sandbox, developer, scratch), `AccessPolicy` (read_only, read_write), `RecentKind` (workspace, artifact, source_file); a `DisplayName` type (trimmed, 1 to 80 characters, no control characters, refused if the redactor would change it); the `RegistryRepository` port; typed errors `RegistryConflictError`, `RegistryNotFoundError`, `RegistryArchivedError`, `RegistryVersionError`.
- `src/dataloaderpp/infrastructure/locations.py`: `APP_FOLDER`, the data and config folders from `DLPP_DATA_DIR` or `platformdirs` (local, not roaming); `infrastructure/preferences` switches to it.
- `src/dataloaderpp/infrastructure/registry/`: `SqliteRegistry` over `registry.sqlite` with foreign keys on, every change in one transaction, numbered migrations tracked in `PRAGMA user_version` (a newer file is refused, never downgraded), owner-only file permissions, case-insensitive sibling name uniqueness among active rows, and a partial unique index allowing at most one active production environment per org family. No delete statement exists: archive sets status and time and keeps the row.

Part 2, service and recents:

- `src/dataloaderpp/application/environments/registry.py`: `RegistryService` over the port: create, rename, archive, list and search clients; create, rename, archive and list org families and environments under an active parent; production environments default to read-only; archive never cascades and an archived parent refuses new children.
- Recents in the same service (STO-08): `record_recent`, `list_recents` and `clear_recents` scoped to one client or to Unassigned; entries hold an own ID, or a path only for a source file opened from outside a workspace; at most 20 per scope, newest first; Remember recents (default on) lives in `registry.sqlite`, and turning it off stops recording and clears every entry.
- Logging: registry events carry IDs, kinds and counts only, never a client, family or environment name.
- `src/dataloaderpp/bootstrap.py`: `open_registry(environ)` builds the service over `SqliteRegistry` at the data folder.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes join the ADR-0020 table (conflict, not found and archived refuse with 3; a newer registry file is internal, 4).

## Out of scope

- Bindings, connection profiles, verification and duplicate-org detection (§5.1.1 `ENV_BINDING`, `CONNECTION_PROFILE`): with the first sign-in, INT-021 and INT-023.
- The workspace index and its path check: INT-007, which adds its table through the migration list started here.
- `dlpp client`, `dlpp env` and the AC-38 two-client scan: INT-047. The tree, details panel and Settings switches: INT-012 and INT-013.
- Client policies (`policy_ref`), including a policy that turns recents off for one client: with the first policy work; the column is not added until then.
- Per-client UI state (expanded nodes, last selection): INT-013, in the same file through a later migration.
- Export and import of registry configuration (ENV-05): backlog.

## Constraints

- `core` stays standard library and Pydantic only; `application` reaches SQLite only through the port; only `infrastructure/registry` opens `registry.sqlite` (STO-05, import-linter).
- `registry.sqlite` never holds a secret, token, key or record value (STO-01, ENC-06): no column can hold one, names that look like secrets are refused, and a test scans the file after a session for planted values and secret patterns.
- Client names are sensitive: never in a log line, an exception message or a file name.
- Tests never touch the real data folder (the session guard sets `DLPP_DATA_DIR`).
- Tests that must not change: all of INT-001's, INT-002's, INT-003's, INT-005's and INT-008's. Assertions that may change, and why: none; `preferences_path` keeps its result after moving to `infrastructure/locations.py`.

## Decisions made before starting

- IDs use INT-005's `new_id`: a short prefix and a UUID4 in hex (`client_…`, `family_…`, `env_…`, `recent_…`), stable across renames (ENV-05).
- Names compare by Python `casefold()` after trimming and collapsing spaces, stored as a separate key column, so "ACME" and "acme " clash among active siblings while an archived "Acme" does not block a new one.
- One production per family is enforced by the database index, and the service turns the clash into `RegistryConflictError` (ENV-02); zero production is allowed.
- Archive is one-way in 0.1.0. Restoring an archived node is a later decision, recorded in the backlog.
- Remember recents off also clears existing entries, because the user chose not to keep them.
- Two commits under one intent, as INT-008 did, because ain-kit intent IDs are numbers only.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/registry.py
- src/dataloaderpp/infrastructure/locations.py
- src/dataloaderpp/infrastructure/preferences/*
- src/dataloaderpp/infrastructure/registry/*
- src/dataloaderpp/application/environments/*
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_registry.py
- tests/unit/test_registry_store.py
- tests/unit/test_registry_service.py
- tests/unit/test_locations.py
- tests/unit/test_cli_exit_codes.py
- tests/security/test_registry_has_no_values.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_registry.py` | Models frozen, unknown fields refused; name trimming, length, control characters and secret-looking names refused without quoting them; IDs have the right prefix | Module missing |
| `tests/unit/test_locations.py` | Data and config folders under `DLPP_DATA_DIR` when set, the platform folders otherwise, nothing created | Module missing |
| `tests/unit/test_registry_store.py` | Fresh file migrates to the latest version; a newer file is refused; foreign keys on; round trip of each model; case-insensitive sibling clash; second active production in a family refused, after archive allowed; no row is ever deleted; a failed change leaves nothing behind; owner-only file | Module missing |
| `tests/unit/test_registry_service.py` | CRUD under active parents; archived parent refuses children; archive does not cascade; search by name part; production defaults to read-only; recents scoped per client and Unassigned, capped at 20, newest first, reopened entry moves up; clear per scope and all; Remember recents off stops recording and clears; log lines hold no names | Module missing |
| `tests/security/test_registry_has_no_values.py` | After a two-client session no planted value or secret pattern is in `registry.sqlite`; no column is named like a secret or a value | Module missing |

## Done when

- [ ] Clients, org families and environments can be created, renamed, listed, searched and archived through `RegistryService`, with archive keeping every row
- [ ] At most one active production environment per org family, enforced by the database and refused with exit code 3 by name
- [ ] Recents are client-scoped with Clear recents and Remember recents, and never show another client's entries
- [ ] `registry.sqlite` holds no planted value or secret pattern after a two-client session
- [ ] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
