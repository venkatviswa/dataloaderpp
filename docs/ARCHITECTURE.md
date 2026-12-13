# Architecture

Living document. Update it in the same commit as any new module, layer rule or dependency. Requirements live in [SPEC.md](SPEC.md); this file says where they are built. Versions are pinned only in `pyproject.toml` and `uv.lock`, never here.

## 1. Shape

Two clients, one set of application services. The desktop UI (PySide6) and the CLI (`dlpp`) call the same commands; neither has a rule or a bypass the other lacks (SPEC CLI-01, §4.1).

```mermaid
flowchart TD
    UI["ui/ (PySide6 views, models, workers)"] --> APP
    CLI["cli/ (dlpp, no PySide6)"] --> APP
    APP["application/ (commands, workflows, plans, approvals, router, advisor)"] --> ENG
    APP --> CORE
    ENG["engines/ (profiling, transform, privacy, mapping, validation, reconciliation)"] --> CORE
    APP --> PORTS["ports (interfaces in core/)"]
    CONN["connectors/salesforce/ (auth, schema, adapters, serialization)"] -.implements.-> PORTS
    INFRA["infrastructure/ (keyring, workspace, SQLite, artifact store, registry)"] -.implements.-> PORTS
    CORE["core/ (contracts, typed errors, policy, lineage, redaction)"]
```

## 2. Layers and allowed imports

Enforced by import-linter (`.importlinter`, added in INT-001). A violation fails the gate.

| Layer | May import | Must not import |
|---|---|---|
| `core` | standard library, Pydantic | everything else in the package; PySide6; HTTPX |
| `engines` | `core`, Polars, DuckDB | `application`, `connectors`, `infrastructure`, `ui`, `cli`, PySide6, HTTPX |
| `application` | `core`, `engines`, ports defined in `core` | `connectors`, `infrastructure` (wired at the composition root), `ui`, `cli`, PySide6, HTTPX |
| `connectors.salesforce` | `core`, HTTPX | `application`, `engines`, `ui`, `cli`, PySide6 |
| `infrastructure` | `core`, keyring, SQLite, DuckDB, `cryptography` | `application`, `engines`, `ui`, `cli`, PySide6 |
| `cli` | `application`, `core`, composition root | PySide6, `ui` |
| `ui` | `application`, `core`, composition root, PySide6 | `connectors`, `infrastructure` directly |

The composition root (`src/dataloaderpp/bootstrap.py`) is the only place that builds concrete connectors and infrastructure and hands them to application services.

## 3. Modules

| Module | Responsibility | SPEC | First intent |
|---|---|---|---|
| `core/contracts` | Dataset, artifact, plan, job, approval and lineage models (Pydantic v2); typed errors with exit codes | §5, §11.2 | INT-005 |
| `core/redaction` | Redacting logger and error sanitizer; planted-value canary | §13, CLI-08 | INT-005 |
| `infrastructure/registry` | Client / org family / environment registry, bindings, history, migrations (SQLite) | ENV-01–12, §5.1.1 | INT-006 |
| `infrastructure/workspace` | Client-scoped workspace and artifact store; `DLPP_DATA_DIR`; retention | ENV-09, ENC-01, ENC-06 | INT-007 |
| `infrastructure/secrets` | OS keyring access, per-client namespaces; no plaintext fallback | CON-03 | INT-020 |
| `engines/profiling` | Streaming statistics with exact or labelled sampled results | EXP-03–06 | INT-011 |
| `engines/transform` | Declarative operations and recipes; replay | PREP-01–06 | INT-015 |
| `engines/mapping` | Suggestions, approved mappings, `.sdl` and Excel import | VAL-01, VAL-09, VAL-10 | INT-026 |
| `engines/validation` | Operation-aware preflight checks | VAL-02–07 | INT-027 |
| `engines/reconciliation` | Normalized job and record outcomes, error categories, retry sets | §11.3–11.4 | INT-040 |
| `application/environments` | Registry commands, scope checks, binding lifecycle | ENV-01–12 | INT-013 |
| `application/plans` | Frozen, hashed execution plans and approval records | CLI-05, §11.2 | INT-033 |
| `application/routing` | `ApiRouter.recommend(plan, capabilities)` and API budget preflight | §9.3, BUD-01–05 | INT-035 |
| `application/advisor` | Load Advisor: composes router, preflight, translation and budget; read-only | ADV-01–11 | INT-041 |
| `application/jobs` | Job journal and state machine, recovery | §11.2 | INT-036 |
| `connectors/salesforce/auth` | Delegated `sf` CLI tokens, ECA PKCE, verification; later JWT (and device flow, client credentials if adopted) | CON-01–13 | INT-021 |
| `connectors/salesforce/schema` | Describe, UI API, metadata cache | §9.2 | INT-024 |
| `connectors/salesforce/adapters` | REST query, Collections, Bulk 2.0 ingest and query (MVP); Composite, Graph later | §9.3, §9.6 | INT-037 |
| `connectors/salesforce/serialization` | Versioned payload semantics: nulls, dates, time zones, CSV options | LDS-03, 04, 08 | INT-034 |
| `cli` | `dlpp` commands, `--json`, exit codes | CLI-01–09 | INT-008 |
| `ui` | Shell, Environment Manager dock, grid, screens, Quick Load | §3 | INT-012 |

## 4. Data model

Registry and journal live in `state.sqlite` (no record values, ENC-06). Record data lives only in the client-scoped artifact root.

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : has
    ORG_FAMILY ||--o{ ENVIRONMENT : has
    ENVIRONMENT ||--o{ ORG_BINDING : "verified as (versioned)"
    ENVIRONMENT ||--o{ CREDENTIAL_PROFILE : "signs in with"
    CLIENT ||--o{ WORKSPACE : owns
    WORKSPACE ||--o{ ARTIFACT : holds
    WORKSPACE ||--o{ PLAN : drafts
    PLAN ||--o| APPROVAL : "approved by (plan hash)"
    PLAN ||--o{ JOB : runs
    JOB ||--o{ JOB_EVENT : journals
    PLAN }o--o{ TRANSLATION_TABLE : "binds version of"
```

Key rules: IDs are UUIDs, never names or tree paths (ENV-05). `CREDENTIAL_PROFILE.auth_method` is one of the values in SPEC §5.1.1 and stores only a keyring reference, never a secret. `APPROVAL` stores the plan hash it approves; any change to artifact, mapping, settings, translation table or binding changes the hash and voids it.

## 5. Write path

```mermaid
sequenceDiagram
    participant U as UI or CLI
    participant P as application/plans
    participant R as application/routing
    participant A as connectors/auth
    participant S as connectors/adapters
    U->>P: freeze plan (artifact, mapping, settings, xref version, binding)
    P->>R: recommend API, estimate budget
    U->>P: approve (human, typed confirmation in CLI)
    P->>A: verify org ID and user against binding
    A-->>P: verified or mismatch (blocks)
    P->>R: re-read /limits (BUD-05)
    P->>S: submit plan bytes only
    S-->>P: results, journaled
```

## 6. Tech stack

| Library | Role | Allowed layer | License | ADR |
|---|---|---|---|---|
| Python 3.14 | Runtime | all | PSF | SPEC STD-01 |
| uv | Environments, lock, run | tooling | Apache-2.0 / MIT | SPEC STD-02 |
| PySide6 (Qt for Python) | Desktop UI | `ui` | LGPLv3 (review obligations, SPEC §17) | ADR-0001 |
| Polars | Columnar transforms, CSV/Parquet IO | `engines`, `infrastructure` | MIT | — |
| DuckDB | SQL, joins, spill, encrypted databases | `engines`, `infrastructure` | MIT | ADR-0011 |
| SQLite (stdlib) | Registry and job journal | `infrastructure` | Public domain | ADR-0008 |
| Pydantic v2 | Contracts, settings, file schemas | all but `ui` widgets | MIT | SPEC STD-05 |
| HTTPX | Salesforce HTTP | `connectors` | BSD-3 | ADR-0002 |
| keyring | OS secret store | `infrastructure` | MIT | ADR-0009 |
| cryptography | AES-GCM envelope, HMAC helpers | `infrastructure`, `engines/privacy` (V1) | Apache-2.0 / BSD | ADR-0011 |
| openpyxl | XLSX read (read-only mode) | `infrastructure` | MIT | — |
| RapidFuzz | Mapping suggestions | `engines/mapping` | MIT | — |
| Typer or argparse | CLI parsing (picked in INT-008) | `cli` | MIT / PSF | ADR (INT-008) |
| pytest, pytest-qt, Hypothesis | Tests | tests | MIT / MPL-2.0 | — |
| ruff, mypy, import-linter | Gates | tooling | MIT / BSD | — |
| PyInstaller | One-folder bundles | packaging | GPL with bootloader exception | — |

A new runtime dependency needs a row here and a reason in the commit; a new layer permission needs an ADR. Licenses are to be confirmed in the release license review (RELEASE.md).
