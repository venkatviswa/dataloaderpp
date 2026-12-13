# Architecture decision records

One file per decision, numbered in order. A change that makes or reverses a decision adds an ADR in the same commit with the next free number; nothing else numbers ADRs. SPEC §19 lists ADR-001 to ADR-019; here they are ADR-0001 to ADR-0019.

| ADR | Title | Status |
|---|---|---|
| [ADR-0001](0001-local-first.md) | Local-first instead of hosted processing | Accepted (SPEC v0.4) |
| [ADR-0002](0002-rest-first-router.md) | REST-first multi-API router | Accepted (SPEC v0.4) |
| [ADR-0003](0003-privacy-engine-first.md) | Privacy engine before loader parity | Accepted (SPEC v0.4); release order amended by ADR-0015 |
| [ADR-0004](0004-rules-before-ai.md) | Deterministic rules before AI | Accepted (SPEC v0.4) |
| [ADR-0005](0005-immutable-artifacts.md) | Immutable raw and approved artifacts | Accepted (SPEC v0.4) |
| [ADR-0006](0006-graph-units.md) | Explicit graph units, not global rollback | Accepted (SPEC v0.4) |
| [ADR-0007](0007-no-token-generation.md) | Avoid unverified token generation | Accepted (SPEC v0.4) |
| [ADR-0008](0008-client-registry.md) | Three-level client estate registry | Accepted (SPEC v0.4) |
| [ADR-0009](0009-delegated-signin.md) | Delegated and non-interactive sign-in beside ECA | Accepted (SPEC v0.4) |
| [ADR-0010](0010-cli-from-m1.md) | Headless CLI from M1 over shared services | Accepted (SPEC v0.4) |
| [ADR-0011](0011-encryption-at-rest.md) | Encryption at rest | Proposed, pending DEC-04 (Venkat) |
| [ADR-0012](0012-model-allowlist.md) | Model provenance allowlist | Accepted (SPEC v0.4) |
| [ADR-0013](0013-stable-key-xref.md) | Stable-key cross-org translation | Accepted (SPEC v0.4) |
| [ADR-0014](0014-load-advisor.md) | Rule-based Load Advisor first, LLM layer optional and later | Accepted (SPEC v0.5) |
| [ADR-0015](0015-mvp-first.md) | Loader-first MVP release order | Accepted (SPEC v0.5, DEC-01 decided by Venkat on December 9, 2026) |
| [ADR-0016](0016-signin-methods.md) | Sign-in method set | Accepted (SPEC v0.5) |
| [ADR-0017](0017-preferences-toml-storage-split.md) | Preferences in TOML, state in SQLite, data in DuckDB | Accepted (SPEC v0.6, DEC-17 decided by Venkat on December 12, 2026) |
| [ADR-0018](0018-sql-console-not-jupyter.md) | Local SQL console instead of bundled Jupyter | Accepted (SPEC v0.6; console release set by DEC-16, decided by Venkat on December 12, 2026) |
| [ADR-0019](0019-cli-without-gui.md) | CLI installable and shipped without the GUI | Accepted (SPEC v0.6) |
| [ADR-0020](0020-cli-library-and-exit-codes.md) | Typer for the CLI, and its exit codes | Accepted (Typer chosen by Venkat on December 13, 2026; exit codes INT-008) |

Template for a new ADR: copy any file, keep the headings (Status, Date, SPEC, Context, Decision, Consequences), and take the next number.
