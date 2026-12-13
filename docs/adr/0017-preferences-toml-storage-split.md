# ADR-0017: Preferences in TOML, state in SQLite, data in DuckDB

- **Status:** Accepted (SPEC v0.6, DEC-17 decided by Venkat on December 12, 2026)
- **Date:** December 12, 2026
- **SPEC:** §4.1, §5.4, STO-01–10, ENC-06, AC-38, DEC-17

## Context

v0.5 made the registry global to the installation but showed only a per-workspace `state.sqlite`, so it was not clear where each kind of state lives. Venkat's desktop standard (Profile D) recommends `QSettings` for non-secret preferences, but the headless CLI shares some defaults and must not import PySide6, and `QSettings` on Windows writes to the registry by default. File and folder names often contain client names, so recents need care.

## Decision

One store per kind of state. Global UI preferences go in `preferences.toml` in the platform user config folder, read with `tomllib`, validated by a versioned Pydantic model that rejects unknown keys and written atomically; it never holds paths, names, IDs, URLs, secrets or record values. The registry, the workspace index and client-scoped recents go in the app-level `registry.sqlite`. Each workspace has its own `state.sqlite` for metadata, journal and audit, and one `data.duckdb` for working data. Secrets go only in the OS keyring. Folder locations come from `platformdirs`. This is a deliberate deviation from Profile D's `QSettings`.

## Consequences

The CLI reads the same defaults without PySide6, and preferences can be read, diffed, attached to a bug report and tested without Qt. Qt window state is stored base64-encoded in a `[window]` table. Recents never go in the TOML file. tomli-w and platformdirs join the stack (both MIT, checked from package metadata on December 13, 2026, in INT-008), and Profile D carries a note pointing here.
