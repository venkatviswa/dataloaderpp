# DataLoader++ — Product and Technical Specification

> **Explore. Prepare. Protect. Validate. Migrate.**  
> A local-first, open-source data engineering and privacy workbench for Salesforce.

| Document control | Value |
|---|---|
| Version | 0.3 — multi-client Environment Manager and isolation incorporated |
| Date | December 9, 2026 |
| Status | Draft for architecture and implementation review |
| Application name | DataLoader++ (working name; trademark review pending) |
| Distribution | Windows EXE installer; macOS DMG |
| Application license | Apache License 2.0; third-party licenses apply separately |
| Primary implementation | Python, PySide6, Polars, DuckDB |
| Intended audience | Product owner, architects, contributors, QA, security reviewers |

## Contents

1. [Product vision](#1-product-vision)
2. [Scope and release boundaries](#2-scope-and-release-boundaries)
3. [User experience](#3-user-experience)
4. [Architecture](#4-architecture)
5. [Workspace and data contracts](#5-workspace-and-data-contracts)
6. [Data explorer and profiling](#6-data-explorer-and-profiling)
7. [Data preparation and recipes](#7-data-preparation-and-recipes)
8. [Privacy Studio](#8-privacy-studio)
9. [Salesforce connectivity and schema intelligence](#9-salesforce-connectivity-and-schema-intelligence)
10. [Mapping and preflight](#10-mapping-and-preflight)
11. [Data loading and reconciliation](#11-data-loading-and-reconciliation)
12. [Multi-object sandbox data preparation](#12-multi-object-sandbox-data-preparation)
13. [Security, privacy and compliance](#13-security-privacy-and-compliance)
14. [Non-functional requirements](#14-non-functional-requirements)
15. [Implementation structure and stack](#15-implementation-structure-and-stack)
16. [Testing and acceptance](#16-testing-and-acceptance)
17. [Packaging and open-source governance](#17-packaging-and-open-source-governance)
18. [Delivery roadmap](#18-delivery-roadmap)
19. [Risks and architecture decisions](#19-risks-and-architecture-decisions)
20. [References and glossary](#20-references-and-glossary)

## 1. Product vision

### 1.1 Problem

Salesforce administrators and migration consultants often move between CSV files, spreadsheets, data-cleaning utilities, custom Python scripts, metadata tools and data loaders. Data quality problems are frequently discovered only after an API job fails. Teams that need representative sandbox data face an additional challenge: production identifiers and sensitive attributes cannot simply be copied into non-production environments.

DataLoader++ unifies dataset exploration, repeatable transformation, sensitive-data discovery, privacy-preserving preparation, Salesforce-aware validation, loading and reconciliation in one desktop workspace. The product must be useful even without Salesforce access.

### 1.2 Goals

- Provide a practical alternative to routine native Data Loader workflows without sacrificing predictable execution or visibility into failures.
- Prevent avoidable data quality and mapping errors before an API write.
- Enable controlled preparation of representative, privacy-protected sandbox data before it is uploaded.
- Preserve business relationships, unique keys and relevant test behavior where allowed by the selected privacy policy.
- Support reusable, inspectable, version-controlled recipes rather than one-off spreadsheet edits.
- Run local processing without a hosted application, mandatory account, external AI service or GPU.
- Organize multiple client Salesforce estates in a persistent three-level environment registry, with explicitly scoped connections, workspaces and execution plans.
- Ship self-contained installers for Windows and macOS; no separate Python or Java installation required.

### 1.3 Users and jobs to be done

| Persona | Primary job | Success outcome |
|---|---|---|
| Salesforce administrator | Prepare and load business records | Correct mapping, fewer errors, safe retry |
| Migration consultant | Repeat migrations across environments | Reusable recipes, reproducible results, reconciliation |
| QA / test-data engineer | Populate sandboxes with representative records | Privacy policy applied, relationships intact |
| Privacy / security reviewer | Review handling of sensitive fields | Explicit policy, redacted evidence, fail-closed release gate |
| Data engineer / analyst | Profile and clean a local dataset | Inspectable transformations, portable export |
| Enterprise platform owner | Control org access and operations | Approved OAuth, least privilege, production safeguards |

### 1.4 Operating modes

| Mode | Salesforce required? | Output |
|---|---|---|
| Standalone preparation | No | Cleaned CSV, Parquet, privacy report, recipe |
| Data Loader preparation | Optional for schema validation | Salesforce-compatible CSV and mapping artifact |
| Connected loading | Yes | Insert/update/upsert/delete/export results and reconciliation |
| Privacy-protected sandbox transfer | Yes for direct transfer; no for file-only masking | Masked dataset or controlled sandbox load |

Privacy-protected transfer is a stricter execution profile, not a separate fork of the application. In-place masking of refreshed sandboxes is a later capability because the data already exists in the destination.

### 1.5 Positioning and success measures

The strongest differentiation is **metadata-aware data quality + local-first privacy + safe loading**, rather than generic EDA or a new loader UI alone. Compare against Salesforce Data Loader, Salesforce Data Mask, Dataloader.io, Salesforce Inspector Reloaded, OpenRefine and Power Query through an explicit competitor review before public launch. The differentiation hypothesis is not yet market-validated.

Measure on a synthetic migration benchmark and pilot projects: time from import to validated payload, avoidable rejection rate, percentage of required masking rules completed, reconciliation completeness, repeated-run consistency, peak memory, and time to resolve common failures. No claim of HIPAA compliance, perfect PII discovery or universal superiority is permitted.

## 2. Scope and release boundaries

Priority terms: **P0** = required for the indicated release; **P1** = follow-up after that release's core is stable; **P2** = deferred. These are proposed sequencing decisions, not delivery commitments.

| Capability | First useful preview | V1.0 target | Later |
|---|---|---|---|
| CSV/Excel import, grid, profiling | P0 | Robust, Parquet support | More formats and connectors |
| Cleaning, filtering, exact duplicates, recipes | P0 | Joins, configurable survivor rules, fuzzy review | Visual DAG builder |
| Privacy discovery, structured masking, policies | P0 in privacy preview | Structured policies and strict sandbox gate | Advanced privacy metrics |
| Free-text handling | Drop/null/redact entire field | Fail-closed exclusion or reviewed redaction | Optional local NER, document scanning |
| Multi-client Environment Manager | Registry and tree in foundation | Verified client / org family / environment hierarchy, connection profiles, isolation and safe switching | Optional approved discovery and shared templates |
| Salesforce OAuth, metadata, SOQL | Connected preview | Supported query and metadata workflows | Extended object-specific support |
| Field mapping and preflight | Connected preview | Operation-aware schema and lookup checks | More domain rules |
| Bulk operations and results | Loader preview | Export, insert, update, upsert, soft delete via REST/Composite/Bulk 2.0 | Hard delete, additional compatibility adapters |
| Differentiated API support | REST Describe, UI API | Composite Graph pilot; Bulk 1.0 serial and GraphQL read if justified | SOAP, GraphQL writes, CDC, Metadata/Tooling extensions |
| Cross-object identity and references | Core contracts from day one | Explicitly configured parent-child migration with stable external keys | Complex graph orchestration and cyclic repair |
| In-place masking | Not supported | Not required | V1.x, separately reviewed |
| Optional AI, scheduler, CDC | No | No | V2+ |

**Non-goals for V1:** full ETL platform, data warehouse, automatic discovery of all business relationships, unattended migration daemon, generic Salesforce backup/restore, unrestricted production masking, automated legal compliance certification, and a universal all-object sandbox clone. Do not include hard delete in the initial public release.

## 3. User experience

### 3.1 Primary workflow

```mermaid
flowchart TD
    A[Create or open workspace] --> B[Import file or query source org]
    B --> C[Profile and inspect data]
    C --> D[Build transformation recipe]
    D --> E{Privacy policy required?}
    E -- Yes --> F[Discover sensitive fields and approve policies]
    F --> G[Mask and scan resulting dataset]
    G --> H{Privacy gate passes?}
    H -- No --> F
    H -- Yes --> I[Map to target schema]
    E -- No --> I
    I --> J[Preflight validation]
    J --> K{Blocking issues?}
    K -- Yes --> D
    K -- No --> L{Export or load?}
    L -- Export --> M[Export prepared artifact]
    L -- Load --> N[Review frozen plan and destination]
    N --> O[Execute and monitor job]
    O --> P[Reconcile success, failure and unprocessed rows]
    P --> Q{Remediation needed?}
    Q -- Yes --> R[Create reviewed retry plan]
    R --> J
    Q -- No --> S[Close job and export evidence]
```

For standalone export without a target, mapping and Salesforce-specific validation are skipped; strict privacy validation remains mandatory for artifacts designated as privacy-protected. Transformations may be iterated before the final artifact is frozen.

### 3.2 Desktop shell

Use a workbench layout with contextual tabs rather than a single linear wizard. Retain a guided workflow for new users.

```mermaid
flowchart TB
    subgraph Shell[PySide6 desktop shell]
        Header[Workspace selector | Client / Org / Environment | Activity]
        EnvTree[Dockable Environment Manager]
        Nav[Navigation: Data, Profile, Prepare, Privacy, Map, Validate, Jobs]
        Center[Main pane: virtual data grid, charts, editor, results]
        Inspector[Context pane: field details, issues, policy or applied steps]
        Status[Status: worker progress, API state, local storage]
        Header --> EnvTree
        EnvTree --> Center
        Header --> Nav
        Header --> Center
        Nav --> Center
        Center --> Inspector
        Center --> Status
    end
```

| Screen | Key interactions |
|---|---|
| Home / Workspaces | Open/create workspace; recent projects; quick offline import |
| Environment Manager | Collapsible client / org family / environment tree; search, CRUD, connect, verify, switch and pin source/target |
| Connections | OAuth profiles attached to environment leaves; verified identity and separate source/destination roles |
| Data Explorer | Paginated/virtualized grid; filter, sort, search, explicit raw-view access |
| Profile | Column statistics; distributions; anomaly and duplicate drill-down |
| Prepare | Applied steps, preview diffs, reorder/edit steps, undo/redo |
| Privacy Studio | Detection evidence, policy assignment, masked preview, coverage gate |
| Mapping | Source/target columns, metadata, suggestions, transformations, exclusions |
| Validation | Blocking errors, warnings, unverified rules, affected row filters |
| Load / Export | Immutable plan, operation details, destination, counts and approval |
| Jobs / Errors | Status, progress, server job IDs, result groups, reviewed retry |
| Settings | Storage, proxy, limits, theme, credential policy, retention |

Accessibility: keyboard navigation, accessible labels, color-independent issue severity, scalable fonts, dark/light/system themes. Never use color alone to indicate a production environment. Default previews in privacy mode mask sensitive values; revealing raw values is explicit, policy-controlled and not recorded as plaintext in logs.

### 3.3 Environment Manager (P0)

The Environment Manager is a persistent, dockable left-side connection explorer, independent of any individual migration workspace. It represents three levels, exactly: **Client → Org Family → Environment**. The UI calls the middle level **Org** for simplicity. An org family represents a logical Salesforce production landscape, not a Salesforce API object. Every actual production org and sandbox is a distinct Salesforce org with its own verified org ID. Names below are illustrative only, not assertions about a real client's infrastructure.

```mermaid
flowchart TD
    C[Cigna - client] --> P[Pharmacy Benefits - org family]
    C --> H[Health Insurance - org family]
    C --> M[Provider Management - org family]
    P --> PP[PROD]
    P --> PD[DEV]
    P --> PQ[QA]
    P --> PU[UAT]
    P --> PF[Full Copy]
    H --> HP[PROD]
    H --> HD[DEV]
    H --> HU[UAT]
    M --> MP[PROD]
    M --> MS[SIT]
    classDef prod fill:#fce8e6,stroke:#b91c1c,color:#7f1d1d
    class PP,HP,MP prod
```

Illustrative tree layout:

```text
ENVIRONMENT MANAGER                     +  Search  Collapse
  v Cigna
    v Pharmacy Benefits
      PROD       [Production | Read-only]
      DEV        [Sandbox | Connected]
      QA         [Sandbox | Disconnected]
      SIT        [Sandbox | Disconnected]
      UAT        [Sandbox | Connected]
      Full Copy  [Sandbox | Refresh review required]
    > Health Insurance
    > Provider Management
    ... up to 20+ org families for the client
  > Client B
  > Personal / Learning

Active: Cigna / Pharmacy Benefits / DEV
Source: Cigna / Pharmacy Benefits / PROD
Target: Cigna / Pharmacy Benefits / DEV
```

| ID | Functional requirement |
|---|---|
| ENV-01 | Add, edit, archive and search clients; add/edit/archive org families and environments under the selected parent. Support at least 20 org families per client and multiple sandboxes per family without hard-coded names. |
| ENV-02 | Allow one production environment per org family (zero while setting up, or for standalone developer/scratch-only families), enforced by the registry. DEV, QA, SIT, UAT, staging and other aliases are user-defined and not proof of environment type. |
| ENV-03 | Use a PySide6 QDockWidget and QTreeView with a custom QAbstractItemModel, QSortFilterProxyModel with ancestor-aware filtering, context menus and accessible status icons/text. Support expand/collapse by node, expand/collapse all, hide/show entire dock, restore width and expanded nodes on restart. |
| ENV-04 | Context actions: add child, rename, edit, archive, connect, disconnect, test connection, refresh metadata, view org details, set source, set target, open query editor and open a scoped workspace. Environment-specific actions only on leaf nodes. |
| ENV-05 | Persist registry and non-secret display preferences locally. Use stable UUIDs, never names or tree paths as identifiers. Renaming a node must not break jobs, saved recipes or credential references. Export/import non-secret registry configuration only, requiring re-verification after import. |
| ENV-06 | Display connection state (not configured, disconnected, connecting, verified, expired, identity mismatch, unavailable), verified org type, last verification and explicit production/read-only indicator. Do not connect to all orgs on startup or automatically authenticate on selection. |
| ENV-07 | A leaf may have multiple named credential profiles for different authorized identities; profiles appear in its details panel, not as a fourth tree level. Each operation pins an explicit profile. Default production to read-only. |
| ENV-08 | Selecting an environment updates browsing context only. Source and destination selectors are separate, display full client/org/environment breadcrumbs, and never silently retarget an existing job, mapping or workspace. Show both breadcrumbs and verified org IDs in write approval. |
| ENV-09 | Client is an isolation boundary: scope workspaces, artifact storage, masking keys, secrets, caches, queries, job history and recents to a client; prohibit cross-client direct transfers and ordinary cross-client moves in V1. Offline unassigned workspaces require explicit assignment before connected use. Configuration-only reuse between clients requires explicit export/import and sanitization. |
| ENV-10 | On archive, preserve historical IDs, plans and audit links; block new operations. Disconnect and revoke/delete local credential material only through explicit action. No silent cascading deletion of artifacts or active jobs. |
| ENV-11 | Support manual registration and verified connection in V1. Optional authorized sandbox inventory discovery may be evaluated later; discovered leaves require confirmation and independent credentials/identity verification. Never infer a sandbox relationship from its name. |
| ENV-12 | Sandbox refresh/recreation can invalidate org identity, credentials, metadata and target ID mappings. A changed org ID blocks existing plans and jobs from being retargeted. Require explicit rebind, new target binding version, metadata refresh, invalidation of stale lookup mappings and fresh approval. Preserve prior binding for history. Treat suspected refresh with unchanged identity as requiring review too. |

## 4. Architecture

### 4.1 Principles

1. UI, business logic, processing engines and external systems are separate layers.
2. Core engines import no PySide6 modules and are independently testable.
3. Raw data is immutable; transformed versions and approved artifacts are separate.
4. A privacy-protected artifact is released only through a policy gate. No silent fallback to an unmasked dataset.
5. No implicit Salesforce writes; all writes use a reviewed, versioned execution plan.
6. Persistent state enables safe restart, but credentials and sensitive mapping keys are not stored in application SQLite tables.

```mermaid
flowchart TB
    UI[PySide6 desktop UI] --> APP[Application services and command handlers]
    CLI[Future CLI or SDK] -.-> APP
    APP --> WORK[Workspace and artifact service]
    APP --> REG[Client and environment registry]
    REG --> META
    REG --> KEYS
    REG --> SF
    APP --> JOB[Job orchestrator and event bus]
    APP --> ENG[Core engines]
    subgraph Core[UI-independent core]
        ENG --> PROF[Profiling]
        ENG --> TRANS[Transformation and recipes]
        ENG --> PRIV[Privacy and identity mapping]
        ENG --> MAP[Mapping and schema validation]
        ENG --> REC[Reconciliation]
    end
    JOB --> SF[Salesforce connector]
    MAP --> SF
    SF --> API[Salesforce API router and adapters]
    WORK --> STORE[Managed local artifact store]
    JOB --> META[SQLite metadata and job journal]
    WORK --> META
    PROF --> DATA[Polars and DuckDB]
    TRANS --> DATA
    PRIV --> DATA
    PRIV --> KEYS[OS keyring / approved secret provider]
    SF --> KEYS
    DATA --> STORE
```

### 4.2 Execution model

Qt main thread handles rendering, commands and lightweight view models. Worker threads handle I/O; CPU-heavy work executes through bounded workers or separate processes when beneficial. A worker never manipulates widgets directly. Progress, failure, cancellation and result events cross a typed signal/event boundary. Long operations have resource limits and cooperative cancellation; cancellation does not imply rollback of remote writes.

Data access uses lazy Polars scans and DuckDB for SQL-style queries and joins where justified. Avoid copying entire tables between engines. Define one primary representation per pipeline stage, using Arrow interchange only when necessary. Use a virtualized `QAbstractTableModel` with bounded page/cache sizes. Do not create one widget per cell.

### 4.3 Trust boundaries

```mermaid
flowchart LR
    subgraph Source[Authorized source boundary]
        SRC[Production or legacy system]
        FILE[Approved local input file]
    end
    subgraph Host[Approved desktop host]
        RAW[Restricted raw artifact]
        ENGINE[Local privacy and transform engine]
        KEY[Protected key store]
        SAFE[Approved masked artifact]
        GATE[Privacy and destination gate]
        RAW --> ENGINE
        KEY --> ENGINE
        ENGINE --> SAFE
        SAFE --> GATE
    end
    subgraph Target[Salesforce destination]
        SB[Verified sandbox org]
    end
    SRC -->|Authorized extraction over TLS| RAW
    FILE --> RAW
    GATE -->|Approved masked payload only| SB
    ENGINE --> AUDIT[Redacted audit metadata]
```

The application cannot make an unmanaged or compromised endpoint safe. Production extraction must be approved by the client; controlled host, access and retention are deployment prerequisites.

## 5. Workspace and data contracts

### 5.1 Workspace model

Each workspace represents a migration or local data-preparation project. Connected workspaces belong to exactly one client; unassigned offline workspaces cannot execute connected operations. Environment registry entries are global to the local application installation but accessed through client-scoped services. Workspace metadata is stored in SQLite. Large datasets live in managed, separately protected artifacts. Use immutable artifact IDs, checksums, schema fingerprints and lineage to detect changes. Retain only the data necessary for the selected operation and retention policy.

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : owns
    ORG_FAMILY ||--o{ ENVIRONMENT : groups
    ENVIRONMENT ||--o{ ENV_BINDING : versions
    ENVIRONMENT ||--o{ CONNECTION_PROFILE : authorizes
    CLIENT ||--o{ WORKSPACE : owns
    WORKSPACE ||--o{ DATASET : contains
    DATASET ||--o{ ARTIFACT : versions
    WORKSPACE ||--o{ RECIPE : owns
    RECIPE ||--o{ RECIPE_STEP : defines
    WORKSPACE ||--o{ PRIVACY_POLICY : owns
    WORKSPACE ||--o{ MAPPING : owns
    WORKSPACE ||--o{ CONNECTION_REF : references
    ARTIFACT ||--o{ VALIDATION_RUN : evaluated_by
    WORKSPACE ||--o{ EXECUTION_PLAN : prepares
    EXECUTION_PLAN ||--o{ JOB : creates
    JOB ||--o{ JOB_RESULT : records
    JOB ||--o{ AUDIT_EVENT : emits
    WORKSPACE {
        string id PK
        string name
        string classification
        string retention_policy
    }
    ARTIFACT {
        string id PK
        string dataset_id FK
        string classification
        string sha256
        string schema_hash
    }
    EXECUTION_PLAN {
        string id PK
        string artifact_id FK
        string target_org_id
        string target_environment_id FK
        string target_binding_id FK
        string target_profile_id FK
        string operation
        string plan_hash
    }
    JOB {
        string id PK
        string remote_job_id
        string state
        string plan_id FK
    }
```

Entity relationships are conceptual; foreign-key and versioning details are implementation decisions. The job journal stores counts and references to protected result artifacts rather than raw record values.

### 5.1.1 Environment registry contracts and persistence

```mermaid
erDiagram
    CLIENT ||--o{ ORG_FAMILY : contains
    ORG_FAMILY ||--o{ ENVIRONMENT : contains
    ENVIRONMENT ||--o{ ENV_BINDING : versions
    ENVIRONMENT ||--o{ CONNECTION_PROFILE : has
    CLIENT ||--o{ WORKSPACE : owns
    CLIENT {
        uuid id PK
        string display_name
        string policy_ref
        string status
    }
    ORG_FAMILY {
        uuid id PK
        uuid client_id FK
        string display_name
        string status
    }
    ENVIRONMENT {
        uuid id PK
        uuid org_family_id FK
        string alias
        string expected_type
        string access_policy
        string status
    }
    ENV_BINDING {
        uuid id PK
        uuid environment_id FK
        string verified_salesforce_org_id
        string verified_type
        string instance_url
        datetime verified_at
        int version
    }
    CONNECTION_PROFILE {
        uuid id PK
        uuid environment_id FK
        string oauth_registration_ref
        string secret_ref
        string verified_user_id
        string status
    }
    WORKSPACE {
        uuid id PK
        uuid client_id FK
        string display_name
    }
```

SQLite registry tables use foreign keys, transactional changes, schema migrations, case-insensitive sibling alias uniqueness and a partial unique index enforcing at most one active production-designated leaf per org family. Once connected, also enforce the verified production-role constraint; a mismatch between declared and verified type blocks activation. Detect duplicate active org bindings within and across clients and require explicit resolution rather than silently creating an alias. Use canonical Salesforce IDs for comparison. The client hierarchy is an organizational model, not authoritative evidence of Salesforce sandbox ancestry.

An environment's immutable binding history records the verified org identity and type. Credential profiles hold only opaque secret references; each live session validates the selected binding and authenticated user before use. Scope keyring references by client, environment and profile; masking identity keys are separately scoped by client and approved project/policy. Persist no credentials in the registry export. Archive operations keep historical execution metadata accessible under the same client policy.

Plans capture source/target client, environment, binding, verified Salesforce org ID, profile, API version and policy version where applicable. Offline mode may omit source binding, but connected writes always require a target binding. Bind these into the immutable plan hash. API workers receive immutable connection contexts rather than reading global UI selection. A reconnect to the same verified binding may resume monitoring under the approved identity; changing org or identity requires a new approval/plan as appropriate. Never blindly replay an uncertain remote submission.

### 5.2 Dataset semantics

- Assign immutable local row lineage IDs at import; propagate or explicitly record lineage through filters, deduplication and joins. Never send internal IDs as unmapped Salesforce fields.
- Keep raw lexical values for identifiers, leading zeros, CSV blanks and ambiguous types. Type inference proposes conversions rather than overwriting originals.
- Distinguish missing column, empty string, null and explicitly clear-field intent. Serialize according to the selected API's documented semantics; do not treat these as interchangeable.
- Store imported source file checksum, parsing options (encoding, delimiter, header, quote, locale), schema and version. Reject malformed records or place them into a quarantined artifact with diagnostics.
- Label artifacts `RAW_RESTRICTED`, `DERIVED_RESTRICTED`, `MASKED_UNVERIFIED`, or `MASKED_APPROVED`. Classification does not prove anonymization.
- Record source and output counts, row removal reason, step version and policy version. No raw values in default audit reports.

### 5.3 Portable workspace contents

```text
workspace/
  project.json               # non-secret settings and version references
  recipes/                   # declarative transformation specifications
  policies/                  # privacy rules, never secret keys
  mappings/                  # field maps and schema fingerprints
  state.sqlite               # metadata and job journal
  artifacts/                 # restricted; managed storage abstraction
  reports/                   # redacted reports unless explicitly authorized
```

A shareable workspace bundle contains configuration only by default, never raw files, result payloads, tokens, masking maps or secrets. Relative paths are validated against traversal. Importing a recipe or policy must not run arbitrary code, shell commands or network calls.

## 6. Data explorer and profiling

| ID | Requirement | Priority |
|---|---|---|
| EXP-01 | Import CSV and XLSX; sheet selection, encoding and delimiter controls; Parquet by V1 | P0 |
| EXP-02 | Preview, search, filter, sort, column visibility; virtualized table | P0 |
| EXP-03 | Counts, null/blank counts, inferred types, unique counts, duplicate counts | P0 |
| EXP-04 | Numeric summaries, quantiles, categorical frequencies, string lengths, date range | P0 |
| EXP-05 | Charts and issue drill-down to affected rows; clear sampled/exact labels | P0 |
| EXP-06 | Detect all-null, constant, high-cardinality, suspiciously mixed-format and candidate ID columns | P0 |
| EXP-07 | Outliers using configurable IQR or robust statistics; never auto-delete | P1 |
| EXP-08 | Dataset comparison, correlations, drift and advanced summaries | P1 |

A recommendation to exclude an empty or constant column is advisory: it may be a required field, business flag, integration key or explicit clearing instruction. A target field that is non-writable for the current operation can be excluded from the payload, without deleting the source column.

Profile computes exact row and null counts for supported sources when feasible; approximate distinct counts or sampled distributions must be labeled with the method and sample size. Sensitive field distributions may themselves disclose values: default reports show redacted or aggregate data. Charts include histograms, missingness bars, categorical frequency, duplicate groups and before/after summaries; scatter/correlation are secondary.

## 7. Data preparation and recipes

### 7.1 Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| PREP-01 | Trim, normalize, case conversion, replace, regex, split, concatenate | P0 |
| PREP-02 | Rename, reorder, exclude, derive and cast columns with explicit error policy | P0 |
| PREP-03 | Null/blank handling, explicit fill values and row filters | P0 |
| PREP-04 | Exact duplicates by row or configured business key; review survivor and conflicts | P0 |
| PREP-05 | Dates, time zones, decimals, categorical value maps and locale controls | P0 |
| PREP-06 | Applied steps, preview diff, edit/reorder, undo/redo, replay | P0 |
| PREP-07 | Join / enrich with cardinality and unmatched-key diagnostics | P0 by V1 |
| PREP-08 | Fuzzy duplicate candidates using blocking and similarity; human approval before merge/drop | P1 |
| PREP-09 | Export clean CSV/Parquet and native-loader-compatible mapping where verified | P0 by V1 |

Never silently discard a duplicate group with conflicting values. Survivor rules may select latest by configured timestamp, non-null priority, explicit source precedence or manual choice; ties require a defined deterministic rule. Fuzzy similarity identifies candidates, not truth.

### 7.2 Recipe model

Every transformation is a typed command with version, inputs, outputs, parameters, preconditions and error strategy (`block`, `quarantine`, or explicitly authorized `skip`). Re-running a recipe against new input produces a new immutable artifact and validation run. A changed step invalidates dependent previews, privacy approvals and execution plans.

```yaml
schema_version: 1
recipe_id: contact-preparation
name: Contact import preparation
steps:
  - id: trim-name
    op: trim
    version: 1
    columns: [FirstName, LastName]
  - id: email-format
    op: normalize_email
    version: 1
    column: Email
    on_error: quarantine
  - id: deduplicate
    op: deduplicate_exact
    version: 1
    keys: [LegacyContactKey]
    survivor: latest_by
    order_by: SourceUpdatedAt
    on_conflict: block
  - id: payload-exclusions
    op: exclude_from_payload
    version: 1
    columns: [SourceUpdatedAt, LegacyAuditNote]
```

Email normalization must not assume that all local parts are case-insensitive; domain normalization and optional business-specific rules are separate. `exclude_from_payload` marks columns for export omission rather than physically deleting them from the internal dataset or lineage context.

```mermaid
flowchart LR
    RAW[Immutable input] --> S1[Step 1: normalize]
    S1 --> S2[Step 2: deduplicate]
    S2 --> S3[Step 3: enrich]
    S3 --> D[Versioned output]
    S1 -.-> P[Preview and diagnostics]
    S2 -.-> P
    S3 -.-> P
    R[Versioned recipe] --> S1
    R --> S2
    R --> S3
```

## 8. Privacy Studio

Privacy Studio is a product pillar, not a cosmetic extension. Its purpose is to help authorized users produce safer, useful test data while preserving the relationships needed by business processes. The tool does not guarantee that masking makes data legally anonymous.

### 8.1 Discovery and classification

| ID | Requirement | Priority |
|---|---|---|
| PRV-01 | Detect candidate sensitive fields using column names, patterns and dictionaries | P0 |
| PRV-02 | Incorporate available Salesforce sensitivity/compliance metadata | P0 by connected V1 |
| PRV-03 | Display detection evidence, confidence, type and user classification override | P0 |
| PRV-04 | Require classification and policy coverage for every outgoing field in strict mode | P0 |
| PRV-05 | Full-output scan for supported structured detectors; do not rely solely on sampling | P0 |
| PRV-06 | Free text: exclude, null, whole-field redact or explicitly approved handling; local NER later | P0 |
| PRV-07 | Discover embedded PII/PHI using optional local NER and custom recognizers | P1 |

Supported categories: names, SSN, TIN/EIN, ITIN, phone, email, postal address, birthdate, government identifiers, member/MRN/policy IDs, financial account numbers, usernames, IP addresses, URLs, geographic data, financial attributes and free-text narratives. Detection recognizes candidate formats, not whether an identifier is legally assigned. Country and field context are required for ambiguous identifiers. Unknown binary, encrypted, nested or unsupported content is blocked or excluded in strict mode; attachments are not supported in V1.

A detector result contains `field_id`, category, detector ID/version, confidence, match count, scanned count, and redacted evidence. Users can add custom aliases and patterns with bounded runtime. Detection is not proof of absence of PII: even a full scan has false negatives. Classification decisions are reviewable and bound to schema and artifact versions.

### 8.2 Masking strategies

| Strategy | Example | Safeguards |
|---|---|---|
| Drop / null | Unneeded free text or identifier | Validate field requiredness; drop from payload where possible |
| Fixed redaction | `[REDACTED]` | Not for unique fields unless constraints permit |
| Synthetic substitution | Names, coherent address, test identity | Stable entity key; approved fixtures; avoid real contact channels |
| Deterministic tokenization | Member ID / external ID | Keyed domain separation, collision handling, target uniqueness |
| Format-aware synthetic ID | TIN, SSN, EIN, MRN | Client-approved non-assigned test fixtures or namespace; never claim random IDs are safe |
| Date shifting | Admission and discharge dates | Same offset per defined entity; preserve chronology; not Safe Harbor by itself |
| Generalization | Age band, year, region | Policy-specific granularity; evaluate rare combinations |
| Numeric perturbation / bucketing | Income or claim amounts | Business constraints and explicit loss of statistical accuracy |
| Shuffling | Selected non-identifier attributes | Deferred until privacy and relationship risks assessed |
| Free-text redaction | Narrative or notes | Conservative fallback to dropping/nulling; local NER not a guarantee |

### 8.3 US identifiers and contact safety

A nine-digit number is not automatically a TIN. Use explicitly selected identifier subtypes and client-approved test values. Where a target validation rule requires realistic or checksum-valid values, the product must report an incompatibility if safe fixtures are unavailable, rather than generating arbitrary real-looking identifiers. Unique synthetic namespaces must be checked against target records where appropriate. Do not promise an unassigned TIN/EIN range unless independently verified for that subtype.

Email should use reserved non-deliverable domains such as `example.invalid`, or an explicitly approved organization-controlled sink for testing delivery. Phone numbers should use an appropriate documented test range (for US fictional examples, only the reserved 555-0100 through 555-0199 range where suitable), approved sink or blank; do not generate random live numbers. Addresses use approved fictional/test fixtures and should remain internally consistent across street, city, state and ZIP when required. A plausible generated address can inadvertently correspond to a real location. Sandboxes must independently suppress outbound emails, SMS, calls, payment processing and production integrations; fake contact values alone are insufficient.

### 8.4 Referentially consistent pseudonymization

Masking scope is an explicit combination of client/project, policy version and identity namespace. Stable entities are resolved by an authoritative source ID, not by person name. Two people with the same name must not be treated as one identity. The same person across Contact, Case and Claim must receive consistent attributes where the policy requires that consistency.

```mermaid
flowchart LR
    C[Contact: stable member key] --> R[Canonical identity resolution]
    K[Case: member reference] --> R
    P[Policy: member reference] --> R
    CL[Claim: member reference] --> R
    R --> ID[Scoped identity token]
    SECRET[Secret key from key provider] --> ID
    ID --> G[Versioned synthetic identity generator]
    G --> MC[Masked Contact]
    G --> MK[Masked Case]
    G --> MP[Masked Policy]
    G --> MCL[Masked Claim]
```

Algorithm contract:

1. Canonicalize configured identifiers without losing semantic distinctions such as leading zeros. Reject missing/ambiguous identity keys for required cross-object policies.
2. Resolve aliases and references using approved mapping data. Never infer cross-object identity solely from fuzzy names or addresses.
3. Derive a domain-separated HMAC-SHA256 value using a high-entropy secret, namespace, entity key and strategy version. Use unambiguous length-prefixed or canonical encoding. A bare hash of an SSN/TIN is unacceptable.
4. Derive synthetic attributes or allocate tokens using deterministic, versioned rules. Pin fixture/generator versions. Avoid global random state; execution order and thread count must not alter results within the declared scope.
5. Detect truncation and token collisions. For fields with uniqueness requirements, use protected, persistent allocation state and deterministic collision handling. Block when the available domain is exhausted. Verify target namespace conflicts where applicable.
6. Preserve references through explicit source-key to synthetic-key or target-ID mapping. Do not upload source Salesforce IDs as target lookup IDs across orgs.
7. Keep secret keys and reversible/correlatable mapping state outside ordinary reports and bundles. Destroy or retain them only according to approved policy; rotation creates a new explicit namespace unless an approved migration strategy exists.

HMAC-based stable tokens remain pseudonyms, can enable linkage, and may be vulnerable if secrets are exposed or an attacker can query the mapping. Do not advertise the result as irreversible anonymity. Separate clients and environments by default; sharing a namespace across sandbox refreshes requires a documented, approved use case.

### 8.5 Example masking policy

```yaml
schema_version: 1
policy_id: healthcare-sandbox
policy_version: 1
mode: strict_sandbox
identity_namespace: client-project-qa-v1
key_ref: workspace-keyring/qa-mask-v1
unknown_field_action: block
free_text_default: drop
allow_raw_export: false
objects:
  Contact:
    identity_key: LegacyMemberKey__c
    fields:
      LegacyMemberKey__c:
        classification: sensitive_identifier
        strategy: deterministic_token
        token_domain: member
        unique: true
      FirstName:
        classification: direct_identifier
        strategy: synthetic_first_name
      LastName:
        classification: direct_identifier
        strategy: synthetic_last_name
      Tax_ID__c:
        classification: government_identifier
        strategy: approved_test_fixture
        fixture_set: client-approved-tin-v1
        on_exhaustion: block
      Email:
        classification: direct_identifier
        strategy: synthetic_email
        domain: example.invalid
      Birthdate:
        classification: quasi_identifier
        strategy: date_shift
        offset_days_min: -90
        offset_days_max: 90
      Description:
        classification: unstructured_sensitive
        strategy: drop
      Member_Status__c:
        classification: approved_business_attribute
        strategy: keep
  Case:
    identity_key: LegacyMemberReference__c
    fields:
      LegacyMemberReference__c:
        classification: sensitive_identifier
        strategy: deterministic_token
        token_domain: member
      Description:
        classification: unstructured_sensitive
        strategy: drop
```

This is a partial illustrative policy; it cannot pass strict coverage until **all** outgoing fields, including relationship fields and record type mappings, are classified and required-field effects are resolved. Key references are opaque references, not key material. Date shifting is illustrative test-data masking, not a HIPAA Safe Harbor profile.

### 8.6 Privacy gate and evidence

```mermaid
stateDiagram-v2
    [*] --> Unclassified
    Unclassified --> Classified: review schema and detection
    Classified --> PolicyApproved: approve complete policy
    PolicyApproved --> MaskedUnverified: execute masking
    MaskedUnverified --> Verified: full supported scan and checks pass
    MaskedUnverified --> Blocked: failure or unknown content
    Verified --> MaskedApproved: review evidence and freeze artifact
    MaskedApproved --> Released: verify hash, policy and destination at execution
    Blocked --> Classified: revise policy or input
    MaskedApproved --> Classified: artifact or policy changed
    Released --> [*]
```

The strict gate verifies artifact checksum, policy version, outgoing field coverage, masking execution completion, supported full-output checks, absence of unresolved required rules, uniqueness and configured referential constraints. Unexpected original-value matches are investigated with rules that account for legitimate non-sensitive overlaps; do not rely solely on string equality. Reports include counts by category, transformation status, unresolved findings, scan scope/limitations, exclusions, reviewer and policy fingerprint. A redacted report is not proof of regulatory compliance.

Any edit, rejoin, lookup enrichment or retry after masking invalidates relevant approval unless performed against the frozen artifact without changing payload. Revalidate the final outgoing bytes, not just an earlier table version. Strict mode provides no one-click override that releases unreviewed raw data. Store the payload as an immutable approved artifact; prevent execution from substituting source paths.

### 8.7 Industry starter policies

Ship templates as editable proposals, disabled until reviewed: general CRM (Contact/Lead/Account), healthcare (patient/member, MRN, claims, notes), financial services (TIN, income, banking identifiers), insurance (policy/claim/beneficiary), public sector (citizen identifiers, household and eligibility data). Templates cannot infer a client's custom schema or regulatory requirements. Community contributions must use synthetic examples only.

## 9. Salesforce connectivity and schema intelligence

### 9.1 Authentication and connection profiles

- CON-01: OAuth authorization code flow with PKCE through the system browser; use an approved redirect URI and validate state, issuer/instance and callback. Prefer client-managed External Client Apps (ECAs); existing approved Connected Apps may be supported. Salesforce restricts new Connected App creation beginning Spring '26 [S10]. Public desktop clients must not embed a confidential client secret. Validate loopback redirect support and org policies in an early integration spike; do not invent a bypass for MFA, SSO or device controls.
- CON-02: Support named connection profiles under Environment Manager leaves, My Domain, production and sandbox login contexts; honor proxies and enterprise trust stores without disabling TLS validation.
- CON-07: Pin an immutable client/environment/binding/profile context for each operation. A mismatch between expected and verified org type or ID must block execution; switching the UI context cannot change a running job. Implement explicit rebind and refresh invalidation per ENV-12.
- CON-03: Store credentials via an OS-backed keyring or approved provider; fail securely if no secure backend is available. Use least-privilege scopes; revoke/disconnect and clear cached authentication on request. Never save passwords, session IDs or tokens in logs, project files or URLs displayed to users.
- CON-04: Verify org ID, authenticated user, permissions, environment and API version after authentication. Determine sandbox status via a permitted authoritative org query (e.g., `Organization.IsSandbox`); do not trust hostname or profile label alone. Unknown environment blocks strict-mode writes. Default production to read-only; separately enable ordinary production writes with explicit policy and confirmation. Privacy masking writes to production remain disallowed.
- CON-05: Discover supported versions using `/services/data/`, pin a tested version per connection/operation, use `/limits` and response limit headers where available. Capability registry includes object-level support, permissions, versions, operation, transaction scope, and serializer behavior. Never silently downgrade an API if semantics change.
- CON-06: Read metadata with an org/user/API-version scoped cache; invalidate on refresh, schema drift or changed permissions. Revalidate critical schema and destination before submission.

### 9.2 Object explorer and schema service

Fetch REST global and object describe; show field API names, labels, data types, length/precision/scale, createability/updateability, nillability, defaults, external ID and uniqueness attributes, reference targets, relationships, picklist values and available sensitivity metadata. Enrich with UI API object info and record-type/dependent picklists where supported [S7]. UI rules and page-layout requiredness are not necessarily enforced by data APIs [S8]; label these as business-policy checks, distinct from server constraints. Display unknown permissions or unavailable metadata explicitly.

SOQL workbench: read-only query editor, field/object autocomplete, safe parameter rendering for generated queries, query preview, pagination and streaming export. Support `query` and `queryAll` with explicit deleted/archived-record semantics; show selected fields, filter, expected scope, org and API. Reject non-query operations in the query UI; do not execute arbitrary Apex. Export selection, count, source query and artifact hash in a restricted manifest. Avoid unrestricted full-org exports by default.

### 9.3 API portfolio and selection (research-backed decision)

**Decision: REST-first, not SOAP-first.** The execution layer is a capability-aware API router, rather than a thin wrapper over one loader API. Salesforce recommends synchronous batched operations for smaller datasets and Bulk API 2.0 for large jobs (roughly over 2,000 records, a guideline rather than a fixed limit) [S1, S2]. Composite Graph is the major differentiator for connected test-data loading; GraphQL is a separate interface for exploration. Neither replaces bulk ingestion.

Priorities in this section: P0 = core connected/loader release; P1 = differentiated extension, with Composite Graph targeted for V1 if the graph pilot passes; P2 = later/compatibility; Future = outside V1.

| API / resource | Purpose in DataLoader++ | Priority | Constraints / design notes |
|---|---|---|---|
| REST sObject Rows, Describe, Query/QueryAll, Limits | Single-record changes, previews, schema and org capability discovery | P0 | Respect permissions, pagination, response size; single-record unit of work |
| REST sObject Collections | Small flat batches, insert/update/upsert/delete | P0 | Up to 200 records per supported write request; upsert uses one object type and external-ID field; explicit `allOrNone` [S5] |
| REST Composite | Related operations using reference IDs; small transactional units | P0 | Up to 25 subrequests; at most 5 query/queryAll/collections subrequests; nested transaction semantics require tests [S4] |
| Bulk API 2.0 ingest + query | Large CSV jobs, export, insert/update/upsert/soft delete | P0 | Asynchronous; parallel server processing; partition by payload bytes and object limits; not globally atomic [S2, S6] |
| UI API | Record types, dependent picklists and user-aware object information | P0 | Object coverage differs from REST; use as schema enrichment, not bulk transport [S7] |
| REST Composite Graph | Parent-child transactional loading, graph preview, test-data bundles | P1 (V1 target) | Up to 500 nodes total per payload; up to 75 graphs; max depth 15; max 15 distinct endpoint/method/object/version combinations; graph-level rollback; supported sObject endpoints only [S3] |
| Bulk API 1.0 | Explicit serial processing for lock-heavy jobs; compatibility for special supported operations | P1 | Client-managed batches; separate adapter and result mapping; Bulk 2.0 has no serial-mode setting [S6] |
| GraphQL API | Selective multi-object exploration, nested preview, supported aggregates; optional controlled mutations | P1 read / P2 write | UI API object coverage, query/relationship limitations and versioned schema; mutations GA v66.0+, not bulk writes [S9] |
| sObject Tree | Insert-only nested parent-child trees | P2 | Useful if a simpler tree workload justifies dedicated support; up to 200 records per request; do not confuse with graph [S5] |
| REST Composite Batch | Independent heterogeneous requests | P2 | No transaction-wide rollback; not default for data migrations |
| SOAP Partner API | Compatibility with verified legacy requirements | P2 | Do not implement solely for parity; use session/OAuth safely; assess specific header/operation needs and WSDL maintenance |
| Metadata API / Tooling API (read-only) | Retrieve supported schema details, validation-rule and automation inventory, deployment diagnostics | P2 | Additional permissions and complex metadata semantics; not a record loader; no automatic rule disabling or metadata deployment |
| Salesforce Files via REST / ContentVersion | Masked or synthetic attachment transfer | P2 | Separate binary scanning, multipart, access and retention design; unsupported in V1 privacy transfers |
| Pub/Sub API + Change Data Capture | Future incremental replication / change feeds | Future | Event durability typically 72 hours; persist replay/checkpoints, handle gaps with full reconciliation [S11]; no always-on service in V1 |
| Connect REST, Analytics, Data Cloud APIs, industry-specific APIs | Specialized workflows | Future / plugins | Only with validated use case and separate permissions/entitlements; not core CRM CRUD |

Do not implement every API simply because it exists. REST/Collections/Composite/Bulk 2.0 cover the core. UI API improves validation, Composite Graph improves related-data loads, Bulk 1.0 solves a real locking constraint and GraphQL improves exploration. SOAP is optional. Hard delete remains out of initial public scope even if the adapter supports it.

```mermaid
flowchart TD
    A[Validated operation plan] --> B{Read or write?}
    B -->|Read| C{Purpose and volume}
    C -->|Metadata and picklists| UI[REST Describe plus UI API]
    C -->|Large extract| BQ[Bulk 2.0 Query]
    C -->|Interactive relationship exploration| GQL[GraphQL if supported]
    C -->|Ordinary SOQL or preview| RQ[REST Query]
    B -->|Write| D{Dependent records with atomic unit?}
    D -->|Yes| E{Fits Composite limits?}
    E -->|Yes| CO[Composite]
    E -->|No| F{Fits Graph limits and supported?}
    F -->|Yes| GR[Composite Graph]
    F -->|No| STOP[Block or redesign transaction scope]
    D -->|No| H{Lock-heavy and serial required?}
    H -->|Yes| V1[Bulk 1.0 serial or controlled synchronous batches]
    H -->|No| I{Large independent dataset?}
    I -->|Yes| V2[Bulk 2.0 ingest]
    I -->|No| J{One record?}
    J -->|Yes| ROW[REST sObject Rows]
    J -->|No| COL[sObject Collections]
```

Router inputs: operation, selected objects, record count estimate and byte size, dependency DAG, required atomicity, external keys, supported API capabilities, API limits, expected locking, retry safety, connection restrictions and explicit override. The UI must explain the chosen API, expected calls/jobs, transaction boundary and trade-offs. A user override is accepted only if compatible with operation, policy, version, limits and required atomicity. If a graph is too large, never split an atomic business unit without approval; show alternative staged plan and its partial-commit risks. No silent API switch after ambiguous write outcomes.

### 9.4 Composite Graph — differentiated sandbox seeding

Use a graphical relationship plan to build independent business units, e.g., one synthetic household with members, policies and cases. Convert planned nodes to sObject REST subrequests, use stable local reference IDs to resolve dependent records, and return per-graph/per-node results. The scope of atomicity is one graph, not the entire envelope. Salesforce documents a halt threshold after 14 graph failures are exceeded; remaining graphs may be `PROCESSING_HALTED` [S3]. Classify these separately from failed and committed units.

```mermaid
sequenceDiagram
    actor U as Consultant
    participant P as Graph planner
    participant V as Privacy and validation gate
    participant S as Salesforce Composite Graph
    participant J as Job journal
    U->>P: Select masked household, contacts and cases
    P->>P: Resolve dependencies and graph budget
    P->>V: Freeze graph payload and destination
    V-->>P: Approve or block
    P->>J: Persist graph and node reference mapping
    P->>S: POST composite/graph
    S->>S: Resolve node references within each graph
    S-->>P: Per-graph and per-node outcomes
    P->>J: Record committed, rolled back or halted graphs
    J-->>U: Show results and safe retry units
```

Graph planner must validate acyclic dependencies, operation support, limits, required external keys, graph-specific reference IDs and target permissions. Preflight does not execute remote writes. Cycles requiring multiple phases are not atomic across phases and are deferred until explicit repair design. Graph requests must be compiled from masked artifacts, not assembled from unclassified source data. Never retry individual nodes in a rolled-back graph as though they were independently committed.

### 9.5 GraphQL explorer

Offer an optional generated GraphQL query builder for supported relationship views (e.g., Account with Contacts), field selection and schema introspection. Normalize nested results into explicit tables or a relationship preview; do not flatten one-to-many relations implicitly or miscount records. Respect cursors, query limits and object coverage. Inspect GraphQL `errors` even on HTTP 200 and represent partial data. For v66.0+ mutations, add a separate feature flag only after version/capability and transaction tests; child relationship creation and other limitations mean GraphQL must not replace Composite Graph [S9]. No unrestricted query history containing raw sensitive literals.

### 9.6 Connector interface and API contracts

```mermaid
classDiagram
    class SalesforceAdapter {
      <<interface>>
      +capabilities(context) CapabilitySet
      +validate(plan) ValidationResult
      +submit(plan, artifact) JobHandle
      +poll(handle) JobStatus
      +collect(handle) ResultManifest
      +cancel(handle) CancelResult
    }
    SalesforceAdapter <|.. RestAdapter
    SalesforceAdapter <|.. CompositeAdapter
    SalesforceAdapter <|.. GraphAdapter
    SalesforceAdapter <|.. BulkV2Adapter
    SalesforceAdapter <|.. BulkV1Adapter
    SalesforceAdapter <|.. GraphQLAdapter
    class ApiRouter {
      +recommend(plan, capabilities) RoutingDecision
    }
    ApiRouter --> SalesforceAdapter
```

Keep read/schema clients separate from write adapters internally; synchronous adapters can return immediately terminal handles. Normalize results to lineage key, graph/unit ID, remote ID when available, operation, outcome, structured errors, retry eligibility and remote correlation ID. Preserve raw API results only in restricted storage. Define API-specific serializers (null semantics, external ID path encoding, CSV escaping, reference syntax, dates, precision). HTTP success alone is never proof of record success. Use HTTPX or equivalent direct HTTP clients for endpoints not covered by a reviewed SDK; optional `simple-salesforce` wrapper for proven calls. No dependency on Java Data Loader runtime.

## 10. Mapping and preflight

| ID | Requirement | Priority |
|---|---|---|
| VAL-01 | Map source columns to writable target fields; suggest by exact API name, label, aliases and type-aware similarity | P0 |
| VAL-02 | Differentiate insert/update/upsert/delete/read semantics, required values, defaults, explicit clear intent and external IDs | P0 |
| VAL-03 | Validate length, precision, dates, Boolean values, restricted picklists and available record-type rules | P0 |
| VAL-04 | Validate lookup references against destination using bounded set-based queries; resolve by configured target external keys | P0 |
| VAL-05 | Detect duplicate input keys and ambiguous target external IDs; do not guess matches | P0 |
| VAL-06 | Warn on field-level access, unknown metadata, relationship or unsupported object/operation | P0 |
| VAL-07 | Preview proposed changes and produce row/field rule diagnostics, readiness counts and clean export | P0 |
| VAL-08 | Optional read-only inventory of validation rules, flows, triggers and duplicate rules; warn about runtime effects | P2 |

Field mapping approval persists source/target fingerprints and operation. Read-only and formula fields are suggested for exclusion, not silently removed. Preserve source column provenance. A mapping can use constants, field transforms and approved lookup tables. Never manufacture business-required values automatically. Record readiness states: `PASS_LOCAL`, `WARNING`, `BLOCKED`, `UNKNOWN`; unknown required checks block strict release. Allow explicit exclusion of invalid rows with manifest and audit trail. No universal Salesforce dry-run API is assumed: runtime validation rules, duplicate rules, automation, permissions, record locks and concurrent changes can still cause errors. A test load is a real write and requires separate authorization.

## 11. Data loading and reconciliation

### 11.1 Operations

V1: REST/SOQL and Bulk 2.0 query/queryAll, insert, update, upsert, and soft delete (permission-controlled; disabled by default until explicitly enabled). Standalone export clean CSV/Parquet, native Data Loader-compatible mapping export if verified with official loader. No hard delete or unrestricted mass updates. Before any write, show target org/user, object, operation, estimated rows, API, atomicity, privacy status, payload checksum and expected side effects. Destructive operations require explicit typed confirmation and permission; no production write by default.

### 11.2 Durable job state and cancellation

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Preflighted: validation and policy checks
    Preflighted --> Approved: user confirms immutable plan
    Approved --> Submitting: persist local intent
    Submitting --> Running: remote handle saved
    Submitting --> Unknown: response lost
    Running --> Collecting: terminal remote status
    Running --> CancelRequested: user cancels
    CancelRequested --> Collecting: remote outcome known
    CancelRequested --> Unknown: remote outcome uncertain
    Unknown --> Collecting: reconcile remote state
    Collecting --> Succeeded: all expected committed
    Collecting --> Partial: some committed
    Collecting --> Failed: no confirmed success and terminal failure
    Collecting --> Unknown: missing or ambiguous evidence
    Partial --> Draft: create new retry plan
    Failed --> Draft: approved retry when safe
    Succeeded --> [*]
```

Bulk 2.0: create job, persist remote ID, upload approved CSV, mark UploadComplete, poll, collect successful/failed/unprocessed results and reconcile. Query jobs: download all pages before marking complete; track locator/checkpoint and manifest. Set bounded polling, timeouts, backoff/jitter and honor rate-limit guidance. Enforce payload byte and job limits from current docs and supported version; use conservative configurable partitions. Salesforce cleans terminal bulk jobs after the documented retention period (see [S2]); collect results promptly. Closing the app must not imply a server job is canceled. Persist status and resume monitoring when reopened. No promises of exactly-once execution; an ambiguous submission is not automatically retried.

### 11.3 Result lineage and error workbench

Persist remote job IDs and per-unit correlation keys; match results using stable input identifiers supported by the operation, not assumed response order or a fabricated extra Salesforce field. For indistinguishable rows where reliable mapping is unavailable, report ambiguity and block automatic retries. Reconcile mutually exclusive outcomes: committed, failed, rolled back, unprocessed, excluded, unknown; every planned lineage unit must be accounted for. Group errors by object, field and code (e.g., `REQUIRED_FIELD_MISSING`, `INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST`, `UNABLE_TO_LOCK_ROW`). Preview corrections, make a new recipe version and regenerate a retry artifact. Re-run privacy gate for any changed bytes; retry only confirmed safe units. Prefer verified unique external IDs for replayable upsert; account for automation side effects even on upsert. Never blindly replay inserts or ambiguous timeouts.

### 11.4 Recovery and verification

Optional approved pre-update snapshot captures only required fields, with restricted storage and explicit retention. A compensating plan is not a transaction rollback; automation, deletes, cascades and later edits may make reversal unsafe or impossible. Show conflicts and require approval. Verify record counts, mapped keys, selected transformed attributes, orphan references and representative business invariants. Reports contain redacted totals, policy/schema/plan hashes, remote job references subject to policy, and unresolved outcomes. Full raw success/error CSVs are sensitive and never included in ordinary support bundles.

## 12. Multi-object sandbox data preparation

### 12.1 V1 workflow and graph strategy

Select a root population (e.g., approved sample of accounts), permitted related objects and bounded traversal criteria. Resolve a declared relationship DAG and identity namespace, extract only approved fields, stage securely, mask consistently, validate target schema and dependencies, create an execution plan, load and reconcile. V1 supports explicit parent-child relationships with stable source keys and target external-key or ID mapping. Auto-discovering all related objects is not a V1 requirement.

```mermaid
flowchart TD
    A[Select authorized source and verified sandbox] --> B[Define population and relationship scope]
    B --> C[Extract minimum necessary fields]
    C --> D[Resolve identities and relationships]
    D --> E[Apply versioned cross-object masking policy]
    E --> F[Validate privacy, uniqueness and schema]
    F --> G{Atomic household-sized unit?}
    G -->|Yes| H[Composite or Composite Graph]
    G -->|No| I[Topological parent-first Bulk or Collections stages]
    H --> J[Reconcile units and target IDs]
    I --> J
    J --> K{All required relationships resolved?}
    K -->|Yes| L[Redacted verification report]
    K -->|No| M[Quarantine unresolved units and review]
```

Plan object order topologically; for high volumes persist target IDs after each parent stage and rewrite child references. Never confuse source IDs, pseudonymous external IDs and target IDs. Handle missing parents with explicit exclude/block policy. Many-to-many junctions, self-lookups, polymorphic references, multi-currency, Person Accounts and owner/record-type mapping require dedicated fixtures and capability flags; unsupported cases block rather than silently corrupt data. A staged migration is not globally atomic. Composite Graph is for bounded transactional units, not mass migration throughput by default.

### 12.2 In-place sandbox masking (V1.x)

Separate mode after a refresh: verify sandbox, approved isolation/outbound controls, extraction of selected fields, masking, update, post-scan and evidence. Production data already exists in the sandbox before this process; do not market it as pre-load protection. No in-place production masking. Consider object-specific dependencies, immutable fields, uniqueness and audit-retention policies. Require explicit client review; existing sandbox masking is not necessary to ship V1.

## 13. Security, privacy and compliance

| Control | Mandatory behavior |
|---|---|
| Threat model | Consider malicious workspace files, compromised endpoint, confused target org, token leakage, insider access, raw results, temp/spill files, unsafe retries and dependency supply chain |
| Network | TLS validation on; only approved Salesforce and authentication destinations by default; no telemetry, analytics or remote AI unless separately enabled |
| Storage | Restrict permissions; require approved encrypted storage for strict regulated mode; include DuckDB spill, caches, swap, crash dumps, artifacts, logs and backup locations in deployment threat model |
| Secrets | OS keyring or client-approved secret backend; never plaintext fallback; key rotation, revocation, namespace isolation; encryption keys separate from data |
| Logging | Structured redacted logs by default; no payloads, SOQL literals, auth headers, raw identifiers or plaintext exception bodies; sanitize remote error strings |
| Data lifecycle | Explicit retention per raw/derived/results/mapping artifact; cleanup on cancellation, logout and startup recovery; cannot guarantee physical erasure on SSDs, snapshots or backups |
| UI | Mask sensitive previews by default in strict mode; explicit authorized reveal where policy allows; protect clipboard and export actions; screen capture remains an OS risk |
| Supply chain | Lock dependencies, SBOM, vulnerability scanning, signed releases, dependency/license notices; no arbitrary plugin execution in V1 |
| Policy governance | Versioned policy and reviewer evidence, optional organizational signatures later; distinguish local user approval from independent compliance approval |
| Client isolation | Client-scoped repositories, artifact roots, keyring namespaces, cache keys and job queries; no cross-client direct transfer; local grouping is not a substitute for OS-level isolation or enterprise RBAC |
| Target safety | Verify sandbox at submit, enforce masked approved bytes, no raw fallback, no automatic automation disabling, require independent outbound suppression |

HIPAA Safe Harbor and Expert Determination are distinct paths; a general masking recipe, HMAC token or date shift alone does not establish either [S12]. Other regulations and contractual controls require client-specific legal/security review. DataLoader++ is a technical aid, not a certification authority. A local-first design still transmits data to the selected Salesforce endpoint. Raw data may not be permitted on a user workstation at all; use an approved VDI or managed execution host where required. SQLite audit state is not a tamper-proof regulated audit system. Exports are review evidence, not regulatory attestation.

## 14. Non-functional requirements

Provisional engineering targets, to be validated on Windows and macOS baseline (8 logical CPU cores, 16 GB RAM, SSD; synthetic data only). Publish exact test setup, dataset width and distribution; no performance claim until measured.

| NFR | Target / test |
|---|---|
| Responsiveness | Grid first page within 3 seconds for indexed/cached 100k-row dataset; long tasks off UI thread; visible progress and cancel |
| Dataset scale | Profile 1M rows x 30 mixed-type columns; peak process-tree RAM target <= 4 GB under configured spill; 2 GB CSV stress case without out-of-memory on baseline |
| Processing correctness | Row and lineage counts exact; bounded approximate statistics explicitly labeled; no approximate validation of strict constraints |
| Reproducibility | Same input, policy, mapping and pinned engine versions produce same canonical output in declared scope; hash excludes nonsemantic runtime timestamps |
| Reliability | Recover local workspace and known remote jobs after forced termination; no automatic duplicate writes |
| Accessibility | Keyboard navigation, focus states, accessible labels, color-independent status, dark/light themes, HiDPI support |
| Compatibility | Test supported macOS Apple Silicon and Windows x64; evaluate Intel Mac/Windows ARM demand separately; pin documented Python and dependency versions |
| Usability | New admin can import, identify issue, approve fix, validate and export without writing Python |
| Security | No plaintext secrets in workspace/logs; strict-mode tests for every outbound path; no network during offline preparation except explicitly requested approved features |

## 15. Implementation structure and stack

```text
dataloaderpp/
  pyproject.toml
  src/dataloaderpp/
    core/                 # contracts, typed errors, policy, lineage
    engines/
      profiling/          # Polars, streaming statistics
      transform/          # declarative operations, recipes
      privacy/            # detection, strategies, identity vault, gate
      mapping/            # suggestions and approved mappings
      validation/         # operation-aware checks
      reconciliation/     # normalized job and record outcomes
    application/          # commands, workflows, routing, orchestration
      environments/       # registry commands, scope checks, binding lifecycle
    connectors/salesforce/
      auth/               # OAuth and connection profiles
      schema/             # Describe, UI API, cache
      adapters/           # REST, Collections, Composite, BulkV2, Graph, etc.
      serialization/      # versioned API-specific data semantics
    infrastructure/       # keyring, workspace, SQLite, artifact store
      registry/           # client-scoped repository, migrations and binding history
    ui/                   # PySide6 models, views, workers, accessible widgets
  tests/{unit,contract,integration,e2e,security,performance}/
  fixtures/synthetic/
  examples/{recipes,policies,mappings}/
  docs/
  packaging/{windows,macos}/
  .github/workflows/
  LICENSE
  NOTICE
```

| Area | Proposed technology and rationale |
|---|---|
| Runtime / environment | Python 3.13 or 3.14 after packaging and dependency wheel spike; uv or equivalent reproducible lock tooling |
| Desktop | PySide6 Qt Widgets, model/view architecture, PyQtGraph or Qt-compatible plotting (license review required) |
| Processing | Polars lazy scans; DuckDB SQL/joins and bounded spilling; Arrow interchange only as needed |
| Import/export | Polars CSV/Parquet; OpenPyXL read-only Excel or compatible tested reader; preserve lexical IDs; no macro execution |
| Configuration | Pydantic versioned models, JSON/YAML safe parsing, JSON Schema export |
| Local state | SQLite for transactional metadata/journal, managed Parquet artifacts; encrypted volume or approved encrypted backend for regulated deployments |
| Privacy | HMAC via standard library, cryptography for approved encryption, Faker with controlled fixtures, optional Presidio/GLiNER later; no generative LLM dependency |
| Matching | RapidFuzz for suggestions, deterministic joins for identity, NetworkX or simple DAG library for dependency planning |
| HTTP / auth | HTTPX, vetted OAuth client, OS keyring; `simple-salesforce` selectively if contract tests pass |
| Tests | pytest, pytest-qt, property-based tests (Hypothesis), mock HTTP fixtures, gated scratch/sandbox integration |
| Packaging | PyInstaller on each target OS, Windows installer via reviewed tool, macOS .app + DMG, GitHub Actions |

Do not make the UI a dependency of core engines. Favor small typed interfaces over a plugin framework until real integrations justify it. Do not create a shared monorepo with other projects until actual reuse is demonstrated. Optional AI later may suggest mappings/recipes with structured output, no autonomous execution or unrestricted data access; explicit opt-in and approved local/enterprise endpoints only.

## 16. Testing and acceptance

### 16.1 Test strategy

Unit/property tests cover parser, transformations, lineage, deterministic keying, uniqueness collisions, null semantics and mapping rules. Golden tests compare canonical payloads and results across adapters. Contract tests model pagination, API limits, errors, partial failures, token refresh, graph rollback, halted graphs, Bulk 2.0 lifecycle and unknown submissions. Integration tests use authorized sandbox/scratch orgs only with synthetic data; never rely on production customer samples. UI tests exercise keyboard workflows, cancel, retry, close/reopen and user approvals. Security tests inject raw fields, secrets, malicious recipes, alternate payloads, stale org metadata and unsupported binaries. Performance fixtures include 100k, 1M and wide/large-file datasets. Require CI for both OS packaging, offline and connected modes.

### 16.2 V1 release acceptance criteria

| Test | Expected outcome |
|---|---|
| AC-01 Import CSV with leading-zero IDs, malformed rows and blanks | Raw lexical values preserved; invalid rows reported; exact counts |
| AC-02 Transform, undo and replay recipe | Raw artifact unchanged; repeatable result and provenance |
| AC-03 Deduplicate conflicting external keys | Preview and explicit survivor selection; no silent loss |
| AC-04 Mask names, TIN, DOB, addresses, phone and email | Approved strategies applied; safe fixture exhaustion blocks; no live contact channel generated intentionally |
| AC-05 Same member across Contact and Case | Same scoped pseudonym; unique members with identical names remain distinct; separate project keys isolate outputs |
| AC-06 Missing field policy, unsupported content or altered artifact | Strict upload blocked across every adapter and retry path |
| AC-07 Try strict upload to production or unknown environment | No remote write; verify org identity at submit |
| AC-08 Validate record-type picklists, missing required values and read-only fields | Correct diagnostics; label UI policy vs data API constraints |
| AC-09 Load via REST Collections and Bulk 2.0 | Normalized outcomes match actual committed records; account for all input units |
| AC-10 HTTP success with per-record failures, timeout after submit | Partial/unknown states correct; no blind replay |
| AC-11 Restart during bulk job | Recover handle and monitor without resubmission |
| AC-12 Correct and retry a confirmed failure | New version approved; only safe units sent; privacy gate re-run |
| AC-13 Cross-org parent-child transfer | Target references correct; source org IDs not used as target lookup IDs |
| AC-14 Composite Graph pilot (if shipped) | Test 500-node boundary, graph failure rollback, independent success, halted graph, invalid depth and unsupported resource; no atomicity-breaking split |
| AC-15 Bulk 1.0 serial pilot (if shipped) | Explicit serial job; lock recovery and result correlation validated |
| AC-16 GraphQL pilot (if shipped) | Version/object coverage, pagination, partial errors, nested output semantics; mutations gated separately |
| AC-17 Scan logs, temp files and support bundle | No plaintext secrets or uncontrolled raw artifacts; cleanup behavior verified |
| AC-18 Install on clean supported OS hosts | Signed installer, launch without separate Python/Java, upgrade and uninstall tested; retention choice clear |
| AC-19 Performance benchmark | Document timing, memory and known constraints; do not publish unmeasured claims |
| AC-20 Environment registry scale and persistence | Create two clients, 20 org families in one client and 6+ environments per family; search, expand/collapse, rename, restart and restore selection without credential leakage; reject a second production leaf |
| AC-21 Verify and switch environments | Mismatched org/type blocks connection activation; switching tree selection never changes an existing plan or active job; approval displays pinned source and destination breadcrumbs and IDs |
| AC-22 Client isolation | Deny cross-client source/target plans, artifact access, stale cache use and credential reuse through UI and application-service tests; no other-client results in recents or search of scoped data |
| AC-23 Sandbox refresh and rebind | Simulate changed org identity and stale target references; prior plan cannot run against replacement org; rebind creates new version, invalidates cache/mappings and requires reapproval |
| AC-24 Archive and registry export | Historical jobs remain attributable; archived nodes cannot launch new jobs; configuration export excludes secrets, data and masking maps; imported entries are unverified |

Pilot with a synthetic regulated-industry dataset: 10k accounts, 30k contacts, 50k cases, with intentional duplicates, missing values, invalid picklists, reference orphans, sensitive structured fields and risky narratives. Separate small graph fixture for atomic household seeding. Track baseline native loader workflow against DataLoader++ for preparation time and errors, not merely raw throughput.

## 17. Packaging and open-source governance

Application source Apache License 2.0, including contribution and patent terms; dependencies have separate obligations. PySide6/Qt may be LGPLv3, GPLv3 or commercially licensed depending on modules/distribution [S13]. Review chosen Qt modules, dynamic linking/relinkability, notices, license text, corresponding source obligations and installer restrictions with qualified counsel. Do not claim a fully Apache-only binary distribution. Verify license of optional models, fixture datasets, installer tools and all transitive dependencies. No proprietary Salesforce code or trademarks presented as endorsement; review working name before launch.

Windows: native x64 executable installer (PyInstaller bundle with an installer builder), Authenticode signing; macOS: architecture-specific signed .app in notarized DMG, Gatekeeper test and Apple Silicon support first. Build on target OS; CI matrix includes smoke tests, dependency scan, SBOM, checksums, release provenance and third-party notices. Signing credentials kept in protected CI secrets; no keys in repository. Prefer one-folder bundles where needed for license compliance, diagnostics and startup; no assumption that one-file bundling is appropriate. Install with least privilege. No mandatory auto-updater in V1; verified releases and explicit upgrade path, transactional schema migrations and recovery.

Public repo includes README, quickstart, architecture decisions, synthetic demo, contributor guide, code of conduct, SECURITY.md private vulnerability channel, issue templates, roadmap and release notes. No customer org screenshots, real PII or production credentials in issues. Check trademark use and publish independent-project disclaimer. Pilot with admin, consultant, QA and security reviewer cohorts.

## 18. Delivery roadmap

Milestones are sequential capability gates, not fixed dates. Parallelize UI and engines after interfaces stabilize. Use short architecture spikes before committing to library or API choices.

| Milestone | Deliverables | Exit gate |
|---|---|---|
| M0 — foundation | Repo, registry contracts, client-scoped storage, synthetic fixtures, Qt packaging spike, OAuth/ECA sandbox spike, security threat model | Signed packaging feasibility and real permitted auth flow demonstrated; architecture decisions recorded |
| M1 — offline studio | Import, virtual grid, profiling, transformations, recipes, clean export | AC-01–03 and baseline performance |
| M2 — privacy studio | Structured detection, policies, synthetic fixtures, deterministic identities, protected artifacts, privacy gate | AC-04–07 offline/connector contract tests |
| M3 — Salesforce intelligence | Collapsible Environment Manager, verified bindings, named profiles, Describe/UI API, SOQL, field mapping, operation-aware validation | AC-08, AC-20–24 plus auth/security and schema contract tests |
| M4 — loader core | REST Rows, Collections, Composite, Bulk 2.0 query/ingest, job journal, errors/reconciliation | AC-09–12 and real sandbox tests |
| M5 — sandbox seeding | Explicit multi-object parent-child workflow, target key mapping, graph planner and Composite Graph pilot | AC-13–14; defer Graph feature if pilot fails, document scope |
| M6 — differentiated APIs | Bulk 1.0 serial adapter if locking pilot warrants, GraphQL explorer, optional sObject Tree evaluation | AC-15–16 for shipped adapters; no dependency on these for core release |
| M7 — public V1 | Hardening, OS installers, docs, benchmark, usability/security review, open-source governance | AC-17–19 and all required previous gates; no unresolved critical security defect |
| V1.x | In-place sandbox masking, local NER, advanced relationship cases, optional GraphQL writes, selected file transfer | Separate privacy and security acceptance |
| V2+ | Metadata/Tooling advanced checks, conditional SOAP adapter, CLI/SDK/MCP, advanced synthetic data, optional AI, incremental CDC | Demonstrated demand and new threat model |

```mermaid
flowchart LR
    M0[Foundation and spikes] --> M1[Offline EDA and recipes]
    M1 --> M2[Privacy Studio]
    M0 --> M3[Salesforce schema and OAuth]
    M2 --> M4[Safe API router and loader]
    M3 --> M4
    M4 --> M5[Multi-object sandbox seeding and Graph pilot]
    M4 --> M6[Serial and GraphQL extensions]
    M5 --> V1[Public V1 hardening]
    M6 -. optional release gate .-> V1
    V1 --> V2[Advanced privacy and APIs]
```

## 19. Risks and architecture decisions

| Decision / risk | Proposed mitigation |
|---|---|
| ADR-001 Local-first instead of hosted processing | No required cloud service; managed-host deployment prerequisite for raw regulated data |
| ADR-002 REST-first multi-API router | Capability registry, explicit atomicity, testable transport adapters; SOAP only when justified |
| ADR-003 Privacy engine before loader parity | Strict release gate and identity contract early; prevent raw-data bypass across all routes |
| ADR-004 Deterministic rules before AI | Reviewable recipes; optional suggestions later, not autonomous writes |
| ADR-005 Immutable raw + approved artifacts | Lineage, reproducibility and integrity checks; storage/retention management |
| ADR-006 Explicit graph units vs global rollback | Composite Graph pilot; stage bulk loads with compensating plans, no false atomicity claims |
| ADR-008 Three-level client estate registry | Stable client / org family / environment IDs; credential profiles are leaf details; versioned verified org binding, client-scoped storage and immutable job contexts |
| ADR-007 Avoid unverified token generation | Client-approved test fixtures; fail on exhaustion or conflicting validators |
| OAuth and client IT restrictions | Verify ECA/redirect/SSO policies before build-out; support managed VDI and proxy constraints |
| Salesforce automation and record-lock surprises | Explain runtime limits, test synthetic representative workloads, serial fallback only after safe reconciliation |
| Re-identification / privacy detector false negatives | Full field classification, conservative exclusions, client review, threat-specific privacy evaluation |
| Packaging and license friction | Qt license review, OS build spike, signatures/notarization, supported-version matrix |
| Market fit and feature creep | Validate against competing products and real admins; ship standalone value before optional extensions |
| API drift and coverage gaps | Version pinning, capability probing, documented supported objects, regression tests against supported releases |

Open decisions before implementation: supported Python version, Qt modules and redistribution approach, approved OAuth registration/redirect model, artifact encryption implementation and managed-host requirements, exact supported object/operation matrix, masking fixture governance, API auto-selection thresholds based on benchmark, and whether Composite Graph reaches V1 or V1.x. No estimate is a commitment; no benchmark or enterprise security certification has yet been performed.

## 20. References and glossary

Research reviewed December 9, 2026. Salesforce limits and API availability depend on version, permissions, org configuration and licensing; verify current official documentation and actual capabilities during integration. The numerical limits above are documented platform limits, not product benchmarks.

- [S1] Salesforce Developers, [Accessing Object Data with Salesforce Platform APIs](https://developer.salesforce.com/blogs/2024/04/accessing-object-data-with-salesforce-platform-apis): API selection and REST resource comparison.
- [S2] Salesforce Developers, [Introduction to Bulk API 2.0 and Bulk API](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-intro.html), [Bulk API limits](https://developer.salesforce.com/docs/platform/salesforce-app-limits-cheatsheet/guide/salesforce-app-limits-platform-bulkapi.html), [Bulk API differences](https://developer.salesforce.com/docs/platform/api-asynch/guide/bulk-common-diff-two-versions.html), and [Bulk query](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-using-bulk-query.html).
- [S3] Salesforce Developers, [Composite Graph introduction](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-graph-introduction.html), [Composite Graph limits](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-graph-limits.html), [Using Composite Graph](https://developer.salesforce.com/docs/platform/api-rest/guide/using-resources-composite-graph.html).
- [S4] Salesforce Developers, [Composite resource](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-composite-post.html), [allOrNone behavior](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-allornone.html).
- [S5] Salesforce Developers, [sObject Collections create](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobjects-collections-create.html), [upsert](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobjects-collections-upsert.html), [sObject Tree](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-composite-sobject-tree.html).
- [S6] Salesforce Architects, [Integration patterns](https://developer.salesforce.com/docs/atlas.en-us.integration_patterns_and_practices.meta/integ/integ_pat_patterns_platform.htm); Salesforce Developers, [Bulk API planning guidelines](https://developer.salesforce.com/docs/platform/api-asynch/guide/asynch-api-planning-guidelines.html).
- [S7] Salesforce Developers, [UI API dependent picklists](https://developer.salesforce.com/docs/platform/user-interface/guide/ui-api-features-records-dependent-picklist.html).
- [S8] Salesforce Developers, [Object data access and API enforcement](https://developer.salesforce.com/docs/platform/object-reference/guide/obj-ref-data-access.html).
- [S9] Salesforce Developers, [GraphQL query limitations](https://developer.salesforce.com/docs/platform/graphql/guide/query-limits.html), [mutation schema](https://developer.salesforce.com/docs/platform/graphql/guide/mutations-schema.html), [mutation limitations](https://developer.salesforce.com/docs/platform/graphql/guide/mutations-limitations.html).
- [S10] Salesforce Developers, [OAuth and connected/external client apps](https://developer.salesforce.com/docs/platform/api-rest/guide/intro-oauth-and-connected-apps.html), [secure coding for OAuth apps](https://developer.salesforce.com/docs/platform/secure-coding/guide/secure-coding-connected-apps-eca.html).
- [S11] Salesforce Developers, [Pub/Sub API introduction](https://developer.salesforce.com/docs/platform/pub-sub-api/guide/intro.html), [event durability](https://developer.salesforce.com/docs/platform/pub-sub-api/guide/event-message-durability.html).
- [S12] HHS, [Guidance on HIPAA de-identification](https://www.hhs.gov/hipaa/for-professionals/privacy/special-topics/de-identification/index.html) (regulatory reference for client review).
- [S13] Qt, [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html), [Qt LGPL obligations](https://www.qt.io/licensing/open-source-lgpl-obligations); Apache, [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
- Salesforce, [Native Data Loader source repository](https://github.com/forcedotcom/dataloader), for behavior and parity research, not a code dependency.

| Term | Meaning |
|---|---|
| EDA | Exploratory data analysis |
| PII / PHI | Personally identifiable information / protected health information |
| TIN / EIN / ITIN | Taxpayer identification number / employer identification number / individual taxpayer identification number |
| Pseudonymization | Replacing identifiers while retaining potential linkage; not necessarily anonymization |
| Privacy gate | Enforced approval of exact outgoing artifact, complete required policy and verified destination |
| Composite Graph | Salesforce REST resource executing dependent record operations within graph-level transaction boundaries |
| GraphQL | Query/mutation interface based on a typed schema; not Composite Graph |
| SOQL | Salesforce Object Query Language |
| ECA | External Client App |
| CDC | Change Data Capture |
| Lineage | Traceable association between source, transformed rows, payload and result |
| Preflight | Local and read-only checks; not a guarantee of server acceptance |
| Compensating operation | Subsequent corrective write; not a true rollback of a completed remote transaction |

---
End of proposed specification. Mermaid diagrams are editable source for Markdown renderers supporting Mermaid; they describe the intended design, not an implemented application.
