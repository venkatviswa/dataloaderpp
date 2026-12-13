# ADR-0016: Sign-in method set

- **Status:** Accepted (SPEC v0.5)
- **Date:** December 9, 2026
- **SPEC:** §9.1.1, CON-01–13, AC-36

## Context

Clients differ in what they allow; some machines have no browser; CI needs non-interactive sign-in. Salesforce blocks the username-password flow by default in orgs created in Summer '23 or later.

## Decision

MVP: delegated `sf` CLI login first, then ECA PKCE. V1: JWT bearer; device flow and client credentials evaluated (DEC-15). Never: username-password, OAuth or SOAP; no field accepts a password or security token.

## Consequences

Every method ends in CON-04 verification and leaf binding; non-interactive methods follow CLI-06 write rules.
