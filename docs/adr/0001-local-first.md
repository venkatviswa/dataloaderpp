# ADR-0001: Local-first instead of hosted processing

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §1, §4.3, §13

## Context

Client data is often regulated and consultants work across many clients. A hosted service would hold every client's data in one place.

## Decision

All processing runs on the user's machine (or a client-managed host). No cloud service is required; no telemetry, analytics or remote AI by default.

## Consequences

The app cannot make an unmanaged endpoint safe; deployment prerequisites (managed host, volume encryption) are documented, not assumed.
