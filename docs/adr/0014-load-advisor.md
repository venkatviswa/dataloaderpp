# ADR-0014: Rule-based Load Advisor first, LLM layer optional and later

- **Status:** Accepted (SPEC v0.5)
- **Date:** December 9, 2026
- **SPEC:** §11.8, ADV-01–11

## Context

Users start with questions ("200 accounts and 500 contacts, what should I do?"), and a general LLM answer cannot see the org or cite checks.

## Decision

A read-only advisor composes the router, preflight, translation and budget engines and cites a check ID on every line. An optional V2 LLM layer is opt-in, sees findings and schema metadata only (never rows), and cannot create, approve or run anything.

## Consequences

Advice is only as good as the checks behind it; "not checked" must be shown, never implied as passed.

INT-131 (Dec 2026): the advisor also reviews a finished job's failures, on request only. It groups by error code and field and suggests a fix from a rule table, citing a rule ID on every group, and keeps short summaries (codes, fields, counts) for past-failure warnings only when the user turns that on in Settings. No value or Salesforce message is kept or shown.
