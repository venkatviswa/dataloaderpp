# ADR-0008: Three-level client estate registry

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §3.3, §5.1.1, ENV-01–12

## Context

Consultants work across many clients, org families and sandboxes; confusing them causes writes to the wrong org.

## Decision

Client / org family / environment registry with stable IDs; credential profiles are leaf details; versioned verified org bindings; client-scoped storage and immutable job contexts.

## Consequences

Registry migrations must be transactional and tested.
