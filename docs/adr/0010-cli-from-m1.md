# ADR-0010: Headless CLI from M1 over shared services

- **Status:** Accepted (SPEC v0.4)
- **Date:** December 9, 2026
- **SPEC:** §15.1, CLI-01–09

## Context

Recipes and plans need to run in CI, and services need a non-GUI test harness.

## Decision

The `dlpp` CLI is a second client of the same services from the first offline release; approvals are bound to plan hashes; unattended writes only with pre-approved plans and client policy (DEC-06).

## Consequences

Every service has CLI and UI parity tests.
