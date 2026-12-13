# ADR-0005: Immutable raw and approved artifacts

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §5, §7.2

## Context

Loads must be reproducible and auditable.

## Decision

Imports are stored as immutable raw artifacts; every transform writes a new artifact with lineage; plans reference artifact hashes.

## Consequences

Storage grows; retention settings and cleanup are needed.
