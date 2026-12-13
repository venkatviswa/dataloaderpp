# ADR-0004: Deterministic rules before AI

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §4.1, §15

## Context

Users must be able to review and repeat what the tool does to their data.

## Decision

Recipes, mappings and checks are deterministic and reviewable. Optional AI suggestions come later, never autonomous writes.

## Consequences

Features that look like AI (Load Advisor) are built rule-based first (ADR-0014).
