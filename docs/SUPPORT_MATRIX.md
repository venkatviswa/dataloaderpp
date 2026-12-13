# Support matrix

What DataLoader++ supports, by release. "TBC" means not yet confirmed by a spike or a live run; each TBC names the intent that settles it. Update this file in the same commit that changes support.

## Platforms

| Platform | MVP (0.4.0) | V1 (1.0.0) | Notes |
|---|---|---|---|
| Windows 11 x64 | Preview build, unsigned | Signed installer | One-folder PyInstaller bundle |
| macOS on Apple Silicon | Preview build, unsigned | Signed, notarized DMG | macOS version floor TBC (INT-002) |
| macOS Intel, Windows ARM | Not supported | Evaluate on demand | SPEC §14 |
| Python | 3.14 | 3.14 | TBC: PySide6, Polars, DuckDB and keyring wheels for 3.14 on both targets (INT-002, SPEC [S29]) |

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

**API version:** pinned per release; the minimum supported version is TBC (INT-024). Features with known floors: Duplicate Rule header needs v52.0+ (SPEC [S21]); External Client App device flow and client credentials settings need v60.0+ (SPEC [S30]).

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
| CSV (encoding and delimiter controls) | Yes | Yes |
| XLSX (read-only, no macros) | Yes | Yes |
| Parquet | No | Yes |
| Data Loader `.sdl` mapping | Yes (VAL-09) | Yes |
| Excel mapping template | Yes (VAL-10) | Yes |
| Data Loader settings import | No | Yes (LDS-09) |
