# Support matrix

What DataLoader++ supports, by release. "TBC" means not yet confirmed by a spike or a live run; each TBC names the intent that settles it. Update this file in the same commit that changes support.

## Platforms

| Platform | MVP (0.4.0) | V1 (1.0.0) | Notes |
|---|---|---|---|
| Windows 11 x64 | Preview build, unsigned | Signed installer | One-folder PyInstaller bundle |
| macOS on Apple Silicon | Preview build, unsigned | Signed, notarized DMG | macOS 14 (Sonoma) or later: the PySide6-Essentials 6.12.1 wheel is tagged `macosx_14_0` (INT-002) |
| macOS Intel, Windows ARM | Not supported | Evaluate on demand | SPEC §14 |
| Python | 3.14 | 3.14 | Confirmed on Windows x64 and macOS arm64 with CPython 3.14.6: PySide6-Essentials 6.12.1, Polars 2.2.0, DuckDB 2.0.1, keyring 25.7.0 (INT-002) |

## Local storage

Where each store lives per OS (SPEC §5.4, STO-01–10, ADR-0017). Folders come from `platformdirs` (SPEC [S36]). The exact folder name follows the product name review (TBC). INT-006, INT-007 and INT-012 confirm the paths, and AC-38 checks them on both OSs.

| Store | Windows 11 x64 | macOS on Apple Silicon | Notes |
|---|---|---|---|
| `preferences.toml` | User config folder under `%LOCALAPPDATA%` (local, not roaming); folder name TBC | User config folder under `~/Library/Application Support/`; folder name TBC | Global UI preferences only; owner-only permissions (STO-02, STO-03) |
| `registry.sqlite` | User data folder under `%LOCALAPPDATA%`; folder name TBC | User data folder under `~/Library/Application Support/`; folder name TBC | Registry, workspace index, client-scoped recents; no record values or secrets (STO-05, STO-08) |
| Workspace folder (`state.sqlite`, `data.duckdb`, `tmp/`, `artifacts/`) | Default `clients\<client-uuid>\workspaces\<workspace-uuid>\` under the user data folder | Default `clients/<client-uuid>/workspaces/<workspace-uuid>/` under the user data folder | Named by UUID; a user-chosen location warns that the folder name is visible to the OS and backups (STO-06, STO-07, STO-09); tests redirect the data folder with `DLPP_DATA_DIR` |
| Schema cache | `cache\schema\env_<id>\<org id>-v<NN>\` under the user data folder | `cache/schema/env_<id>/<org id>-v<NN>/` under the user data folder | Describe and UI API answers per environment, org and API version, files named by hash so no object name shows; owner-only; safe to delete at any time; never in a support bundle (Venkat, Dec 13, 2026; INT-024) |
| Secrets | Windows Credential Manager | macOS Keychain | Or a client-approved provider; namespaced by client, environment and profile |
| Logs | Platform user log folder; path TBC | Platform user log folder; path TBC | Redacted events only; owner-only permissions |

## Command-line tool

Where the console `dlpp` lives per OS (SPEC CLI-16, ADR-0019). A windowed Windows executable cannot write to a terminal, so the installers ship a separate console executable from the same bundle. Two executables in one PyInstaller bundle were proven on both targets by INT-002; signing and notarizing both are TBC until certificates are approved (REL-05).

| Install route | Where `dlpp` lives | On the PATH | Release |
|---|---|---|---|
| Windows installer | `dlpp.exe` in a `bin` folder of the installation | The installer adds `bin` to the user's PATH (an option, on by default, removed on uninstall) | Signed in 1.0.0 |
| Windows MVP preview (zip, no installer) | `dlpp.exe` inside the one-folder bundle | TBC; until settled, run it by its full path | 0.4.0 preview |
| macOS `.app` | `Contents/MacOS/dlpp` inside the `.app` | Opt-in "Install command-line tool" action links it into `~/.local/bin`; the full path is documented | 0.4.0 preview; signed and notarized in 1.0.0 |
| From source | Installed by `uv tool install`, without PySide6 (the `gui` extra) | Wherever uv puts tool executables | Any release |

## Sign-in methods

| Method | SPEC | MVP | V1 | Notes |
|---|---|---|---|---|
| Delegated Salesforce CLI (`sf`) login | CON-08 | Yes, built first | Yes | `sf` version floor and JSON output contract TBC (INT-003) |
| Browser PKCE with an External Client App | CON-01 | Yes | Yes | Loopback redirect port policy TBC (INT-003) |
| Browser PKCE with an approved Connected App | CON-01 | Yes, where the client allows | Yes | Uninstalled connected apps are blocked for most users since 2025 (SPEC [S15]); surfaced per CON-10 |
| JWT bearer | CON-09 | No | Yes | CI and headless runs |
| Device flow | CON-11 | No | Evaluate (DEC-15) | Whether new orgs block it by default: TBC |
| Client credentials | CON-12 | No | Evaluate (DEC-15) | Token lifetime handling TBC |
| Username-password (OAuth or SOAP) | CON-13 | Never | Never | Blocked by default in orgs created in Summer '23 or later (SPEC [S31]) |

## Salesforce APIs

| API | MVP | V1 | Later |
|---|---|---|---|
| REST Describe, Query, Limits | Yes | Yes | |
| UI API (record types, dependent picklists) | Yes | Yes | |
| REST sObject Collections | Insert, update, upsert | Plus delete | |
| Bulk API 2.0 ingest | Insert, update, upsert | Plus soft delete | |
| Bulk API 2.0 query | Yes | Yes | |
| REST sObject Rows, Composite | No | Yes | |
| Composite Graph | No | Pilot (DEC-11) | |
| Bulk API 1.0 serial | No | If a locking pilot warrants it | |
| GraphQL | No | Read-only explorer if justified | Writes later |
| SOAP, Metadata, Tooling, Files, Pub/Sub | No | No | V1.x or V2+ |

**API version:** pinned per release; the minimum supported version is 60.0 (INT-024): the app picks the highest version the org offers at or below the pinned one, and refuses an org that offers nothing from 60.0 up. Features with known floors: Duplicate Rule header needs v52.0+ (SPEC [S21]); External Client App device flow and client credentials settings need v60.0+ (SPEC [S30]).

## Operations

| Operation | MVP | V1 | Never in V1 |
|---|---|---|---|
| Query / export | Yes | Yes | |
| Insert, update, upsert | Yes | Yes | |
| Soft delete | No | Yes, off by default, typed confirmation | |
| Hard delete | No | No | Yes |
| Set audit fields on create | No | Yes, opt-in per plan (LDS-06) | |

## Objects

MVP target objects for acceptance runs (synthetic data): Account, Contact, Lead, Opportunity, Case, and custom objects with an external ID field. Any other standard object is "untested": the app does not block it, and preflight warns when describe shows an unsupported operation (VAL-06). Object-specific behavior:

| Object | Notes | Status |
|---|---|---|
| Account, Lead, Case | Assignment rules sent explicitly (LDS-01) | MVP |
| Person Accounts | Record-type and field differences | TBC (V1) |
| Task, Event | Polymorphic WhoId and WhatId lookups | TBC (V1) |
| User | Never written; used only for owner translation (XREF) | Read-only |
| ContentVersion and files | Not supported | V1.x |

## File formats

| Format | MVP | V1 |
|---|---|---|
| CSV (encoding and delimiter controls; UTF-8, UTF-16, cp1252, Latin-1) | Yes | Yes |
| XLSX (read-only, no macros) | Yes | Yes |
| Parquet | No | Yes |
| Data Loader `.sdl` mapping | Yes (VAL-09) | Yes |
| Excel mapping template | Yes (VAL-10) | Yes |
| Data Loader settings import | No | Yes (LDS-09) |

UTF-8 is recommended and is the default. Data in any language is fine. The app's own text is English only in V1.
