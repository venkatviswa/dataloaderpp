# ADR-0013: Stable-key cross-org translation

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §10.1, XREF-01–09

## Context

Record IDs differ between orgs; matching by name or position is unsafe.

## Decision

Versioned translation tables keyed by username, DeveloperName or composite keys; ambiguity blocks; table version bound into the plan hash.

## Consequences

Users resolve ambiguous rows explicitly.
