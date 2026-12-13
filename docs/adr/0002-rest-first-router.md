# ADR-0002: REST-first multi-API router

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §9.3, §9.6

## Context

Salesforce offers many APIs with different limits and atomicity. A single loader API either wastes calls or hides partial failures.

## Decision

A capability-aware router picks REST, Collections, Bulk 2.0 or (later) Composite and Composite Graph per plan; SOAP only when justified.

## Consequences

Each adapter needs contract tests and its own result mapping; atomicity is stated per adapter, never implied.
