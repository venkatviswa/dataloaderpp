# ADR-0012: Model provenance allowlist

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §15.2, STD-06–08

## Context

Optional ML models carry provenance and license risk.

## Decision

Default-deny allowlist with an approval record per model; no Chinese-origin models (Qwen, BGE, GTE families excluded); CI and packaging enforce it.

## Consequences

The MVP ships no model; the check exists from INT-001 so it cannot be forgotten.
