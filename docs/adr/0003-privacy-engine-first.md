# ADR-0003: Privacy engine before loader parity

- **Status:** Accepted (SPEC v0.4); release order amended by ADR-0015
- **Date:** December 9, 2026
- **SPEC:** §8, REL-03

## Context

Raw regulated data must never bypass the privacy gate on any route.

## Decision

The privacy gate and identity contract are designed early and every write route goes through the same gate.

## Consequences

Amended by ADR-0015: the privacy studio ships in V1, after the loader MVP. Until then REL-03 makes strict privacy mode refuse connected writes, so there is still no bypass.
