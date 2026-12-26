# Threat model

Scope: the MVP (0.1.0 to 0.4.0), with V1 additions marked. Everything built so far ships in 0.6.0, the first tag. Sources: SPEC §4.3 trust boundaries, §13 security controls, §9.1.1 sign-in, §13.1 encryption, §13.2 threats added in v0.6 (SQL console, notebook export, preferences and recents). Each threat names the control and the test that proves it; a control with no test is an open item in BUILD_PLAN "Known issues".

## Assets

- Client record data in imports, artifacts and Salesforce result files.
- Salesforce access: refresh tokens (keyring), in-memory access tokens from the `sf` CLI, later JWT private keys and client secrets.
- The client estate registry: which org is which, and its verified binding.
- Plans and approvals: what was approved, against which org.
- Local stores (SPEC §5.4): `preferences.toml`, `registry.sqlite`, each workspace's `state.sqlite`, `data.duckdb` and `tmp/`, including console snapshots from V1.

## Trust boundaries

1. User's machine and OS account (trusted only as far as the client's deployment controls allow).
2. Files the user imports (untrusted content).
3. The Salesforce CLI binary and its stored auth (trusted for identity, verified on use).
4. Salesforce orgs over TLS (verified per binding).
5. Third-party packages and build tooling (supply chain).

## Threats and controls

| ID | Threat | Control | Test | Release |
|---|---|---|---|---|
| T-01 | Write to the wrong org (sandbox refreshed, alias reused, user picked the wrong leaf) | CON-04 verification of org ID, user, type and API version at connect and at submit; ENV-12 rebind; breadcrumbs on every target selector | `test_binding_verification.py` | MVP |
| T-02 | Accidental production write | Approval needs "I understand this is a production load" ticked plus the typed short code, checked again at the gate; read-only environments refuse every load; strict workspaces never load to production; writes need binding and client policy both to allow (INT-148) | `test_production_read_only.py`, `test_quick_load_gates.py` | MVP |
| T-03 | Write without informed approval, or approval reused for a changed plan | Frozen plan hash covers artifact, mapping, settings, translation version and binding; approval bound to it | `test_write_requires_approval.py` | MVP |
| T-04 | Token or secret leak through logs, CLI arguments, workspace files, crash reports | Redacting logger, secrets never accepted as arguments (CLI-08), keyring only, `sf` access tokens in memory only (CON-08) | `test_redaction_canary.py` | MVP |
| T-05 | Password capture | No username-password sign-in, OAuth or SOAP; no password field anywhere (CON-13) | `test_no_password_inputs.py` | MVP |
| T-06 | Malicious import or workspace file (formula injection, macros, path traversal, YAML tricks, Parquet size bombs) | Read-only XLSX, no macro execution, Parquet size checked from metadata and decoded text before writing, safe YAML, recipes are data not code (CLI-09), path checks on artifact store | `tests/security/test_malicious_inputs.py` (XLSX cases built in INT-010, Parquet cases in INT-051; YAML and path cases to come) | MVP |
| T-07 | Record data left on disk (temp, spill, results) | Client-scoped artifact root, owner-only permissions, ENC-01 volume check (warn), delete-on-close retention; full encryption per DEC-04 | `test_state_has_no_values.py`, `tests/unit/test_duckdb_store.py` (owner-only files), `tests/unit/test_sealed_workspace.py` (strict workspaces, INT-147) | MVP (interim), V1 (ENC-02–05) |
| T-08 | Cross-client mix-up | Client-scoped repositories, artifact roots, keyring namespaces, caches and job queries (ENV-09) | `tests/security/test_workspace_isolation.py`, `tests/security/test_data_dir_isolation.py` | MVP |
| T-09 | Duplicate writes after a crash or timeout | Job journal with unknown-outcome state; no automatic resubmit; reviewed retry sets (§11.2–11.4) | `tests/integration/test_job_recovery.py` | MVP |
| T-10 | API allocation exhausted, starving the client's other integrations | BUD-01–05 headroom; re-check at submit | `tests/unit/test_core_routing.py`, `tests/unit/test_limits_client.py` | MVP |
| T-11 | Advice treated as a guarantee, or advice path writing | ADV-07 citations, ADV-08 "not checked", ADV-09 read-only via `ReadOnlyTransport` | `test_advisor_read_only.py` | MVP |
| T-12 | Raw regulated data loaded into a sandbox without masking | REL-03 and the §8.6 gate (0.6.0): a strict privacy workspace loads only an approved masked table, never to production or a Developer Edition, and exports nothing else (INT-143, INT-151) | `tests/unit/test_strict_load_route.py`, `tests/unit/test_strict_release.py`, `tests/security/test_strict_export_refused.py` | MVP, V1 |
| T-13 | Unattended CI writes misused | Only pre-approved plan hashes, non-production, policy allows, bound JWT or client-credentials profile (CLI-06, DEC-06) | V1 | V1 |
| T-14 | Supply-chain compromise | `uv.lock`, `uv audit`, SBOM, signed releases, pinned CI actions | RELEASE.md checklist | MVP (lock, audit), V1 (signing) |
| T-15 | Untrusted model bundled or downloaded | Model allowlist, no Chinese-origin models, no runtime downloads (STD-06–08) | `test_model_allowlist.py` | MVP |
| T-16 | V2 LLM layer leaks data | Findings and schema metadata only; payload shown before send; opt-in per client; cannot act (ADV-10) | V2 | V2 |
| T-17 | SQL console reads files, the network or another database (including another client's) | Engine lock-down: external access off, file system disabled, extensions off, configuration locked; console views only (SQL-03, SQL-04) | `test_console_lockdown.py` (AC-37) | V1 (0.7.0) |
| T-18 | SQL console changes data | Statement allowlist plus an engine opened read-only over a snapshot (SQL-02, SPEC §6.1.2) | `test_console_lockdown.py` (AC-37) | V1 (0.7.0) |
| T-19 | Raw values revealed in the console beyond policy | Console never shows more than the Data Explorer; strict mode shows masked artifacts only (SQL-05) | `test_console_lockdown.py` (AC-37) | V1 (0.7.0) |
| T-20 | Literals (record values) in logs, audit, history or saved queries | Fingerprints only in audit; in-memory history; saving warns; bundles exclude saved queries unless picked (SQL-07, SQL-08) | `test_console_lockdown.py` (AC-37), `test_redaction_canary.py` (AC-17) | V1 (0.7.0) |
| T-21 | Runaway query exhausts memory or disk | Limits, timeout and a child process the app can stop (SQL-06) | `test_console_lockdown.py` (AC-37) | V1 (0.7.0) |
| T-22 | Results or notebooks leave without export controls | Results and notebooks are exports with manifest, classification and audit; strict mode exports masked only; no notebook export where encrypted exports are required (SQL-09, NBK-02, NBK-03) | `test_console_lockdown.py` (AC-37) for results; notebook export tests in V2 | V1 (0.7.0, results), V2 (notebooks) |
| T-23 | Preferences or recents reveal client names | Allowlisted preference keys only; recents client-scoped in `registry.sqlite`; UUID folder names (STO-03, STO-08, STO-09) | `test_preferences_scan.py` (AC-38), `tests/security/test_client_isolation.py` (AC-22) | MVP |

## Out of scope

A compromised endpoint, OS-level screen capture, and physical erasure on SSDs or backups (SPEC §13). The app documents these; it cannot fix them.
