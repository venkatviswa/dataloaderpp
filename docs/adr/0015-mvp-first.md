# ADR-0015: Loader-first MVP release order

- **Status:** Accepted (SPEC v0.5, DEC-01 decided by Venkat on December 9, 2026)
- **Date:** December 9, 2026
- **SPEC:** §2, §18, REL-01–05

## Context

A usable tool sooner versus the privacy pillar first.

## Decision

Build the MVP (0.1.0 to 0.4.0) first, then V1 (0.5.0 to 1.0.0). The MVP has no reduced-safety mode (REL-02); strict privacy mode refuses connected writes until V1 (REL-03); the MVP is never described as a masking tool (REL-04).

## Consequences

Amends ADR-0003's release order. The privacy studio's design stays in SPEC §8.
