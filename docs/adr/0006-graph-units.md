# ADR-0006: Explicit graph units, not global rollback

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §9.4, §11

## Context

Bulk loads are not atomic; promising rollback would mislead.

## Decision

Atomic units are explicit (Composite, Composite Graph); bulk loads use staged plans with compensating steps.

## Consequences

UI and docs never claim global rollback.
