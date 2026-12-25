# ADR-0018: Local SQL console instead of bundled Jupyter

- **Status:** Accepted (SPEC v0.6; console release set by DEC-16, decided by Venkat on December 12, 2026)
- **Date:** December 12, 2026
- **SPEC:** §6.1, SQL-01–11, NBK-01–05, CLI-10, AC-37, DEC-16

## Context

People who explore data want to ask it questions in SQL. A bundled Jupyter adds a large, fast-moving dependency tree to both installers to sign and patch; a general Python kernel can read any file the user can and send data anywhere, which walks around the privacy gate, client isolation, redacted logging and export controls; and a local server brings ports, tokens, kernels and a new attack surface.

## Decision

Ship a read-only SQL console in V1 0.6.0 (0.7.0 since the Dec 25, 2026 release order, with loader completion): one read-only statement per run over console views of the current workspace, in a locked-down DuckDB child process over a console snapshot with external access off, file system disabled, extensions off and configuration locked. The console never shows more than the Data Explorer would show the same user, audits by literal-free fingerprint, and treats results that leave as exports. In V2, Open in notebook writes a notebook and a read-only snapshot as an export. Never bundle or install a notebook server or kernel.

## Consequences

The console ships only if the enforcement spike shows SQL-02 to SQL-04 holding under AC-37; it never ships with weaker enforcement. `dlpp sql` gives CLI parity. About 4 intents join V1 0.6.0; the MVP is unchanged.
