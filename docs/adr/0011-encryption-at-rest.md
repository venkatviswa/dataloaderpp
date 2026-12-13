# ADR-0011: Encryption at rest

- **Status:** Proposed, pending DEC-04 (Venkat)
- **Date:** December 9, 2026
- **SPEC:** §13.1, ENC-01–06

## Context

Restricted artifacts sit on laptops.

## Decision

Proposed: OS volume encryption gate in strict mode, DuckDB AES-GCM databases and temp files, Parquet modular encryption, AES-GCM envelope for other artifacts; plain SQLite state with no record values. Not SQLCipher.

## Consequences

Until DEC-04 is decided, the MVP uses the interim storage rule in SPEC §18.2. This ADR is accepted, changed or replaced when Venkat decides.
