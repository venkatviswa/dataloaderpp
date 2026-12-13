# ADR-0007: Avoid unverified token generation

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §8.3

## Context

Generated identifiers can collide with validators the tool cannot see.

## Decision

Use client-approved test fixtures; fail on exhaustion or conflicting validators.

## Consequences

Some synthetic data needs client-provided pools.
