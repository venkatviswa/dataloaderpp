# INT-006 design

## Problem

The app needs one durable place for the client estate (clients, org families, environments) and for client-scoped recents (STO-05, STO-08), with the safety rules that make a wrong environment hard to reach: unique names among active siblings, at most one active production per family, nothing deleted, and no secret or record value ever stored.

## Options considered

| Option | For | Against |
|---|---|---|
| Rules in the service only | One place to read | A second process or a bug could write a second production row |
| Rules in the database (indexes, triggers) plus checks in the service | The file itself refuses bad states; the service gives clear errors | Two places to keep in step |
| JSON file per client | Simple | No transactions, no uniqueness, STO-05 names SQLite |

## Chosen approach

SQLite with STRICT tables. Partial unique indexes on `name_key` for active rows and one partial unique index for active production per family; BEFORE DELETE triggers abort, so archive is the only way out. The service checks parent status and archived state before writing, and the store maps SQLite constraint errors to typed registry errors. Names are compared by `name_key` (casefold, collapsed spaces). IDs are opaque `client_`, `family_`, `env_`, `recent_` values from `new_id`. Recents are one table keyed by scope (client or Unassigned), kind and reference; `seq` orders them and the store trims to 20 per scope. Remember recents off clears every entry and stops recording.

## Interfaces

- `core.registry`: `Client`, `OrgFamily`, `Environment`, `RecentEntry`, `RegistryRepository` port, `RegistryConflictError`, `RegistryNotFoundError`, `RegistryArchivedError`, `RegistryVersionError`, `name_key()`.
- `infrastructure.locations`: `data_dir(environ)`, `config_dir(environ)`.
- `infrastructure.registry`: `SqliteRegistry.open(path)`, `registry_path(environ)`.
- `application.environments`: `RegistryService(repository, *, now, logger)` and `RECENTS_KEEP = 20`.
- `bootstrap.registry_service(environ)`: context manager yielding the service over the data-folder file.

## Risks and how the tests cover them

- A second production or duplicate name slips in: store tests insert through the store and directly; service tests go through the rules.
- A secret typed as a name lands in the file: names that the redactor would change are refused; the security test scans the file bytes after a two-client session.
- A name leaks into logs: the service test captures JSON log lines and checks for IDs and no names or paths.
- An older app opens a newer file: refused with `registry_version` and the file is left alone.
