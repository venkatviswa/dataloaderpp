# Design and structure

Project structure, layering, idempotency, exceptions, retries and performance. Read this before adding a module, a layer or a side effect.

## Project structure and package boundaries

Preferred default for a new packaged application/library:

```text
project-root/
├── AGENTS.md                     # The core contract plus repo-specific rules
├── README.md
├── pyproject.toml
├── uv.lock                       # Commit for reproducible projects
├── .python-version               # Pin 3.14 for local development
├── .gitignore
├── src/
│   └── my_project/
│       ├── __init__.py
│       ├── __main__.py            # Only if CLI/module entry point needed
│       ├── config.py
│       ├── domain/                # Business entities and rules
│       ├── services/              # Orchestration / use cases
│       ├── adapters/              # DB, HTTP, file, provider-specific adapters
│       └── logging_config.py
├── tests/
│   ├── conftest.py
│   ├── unit/
│   ├── integration/
│   └── contract/
├── docs/
│   └── standards/                # These files
└── .github/workflows/ci.yml
```

Use the simplest structure that fits. Avoid artificial layers in small programs. A larger application should separate domain rules, orchestration, infrastructure adapters, and entry points so the first two can be tested without live services. Test by installing/importing the package, **not** by modifying `sys.path` from tests.

Keep desktop/CLI/web presentation frameworks at the boundary; keep business logic independent of Streamlit, FastAPI, HTTP routing, or persistence wiring where practicable.

## Design and dependency injection

### Architecture rules

- Domain modules own pure rules and invariants; service modules orchestrate; adapters handle I/O and third-party APIs.
- External clients should implement typed protocols where mocking/faking is useful.
- Inject dependencies from the application composition root. Avoid importing one global real client everywhere.
- Keep configuration immutable after startup; validate it once and redact secrets in diagnostics.
- Prefer explicit small result objects and domain exceptions over fragile tuples and unstructured strings.
- Separate **planning a change** from **executing side effects**. Use dry-run outputs for costly/destructive workflows.

### Idempotency is a core correctness property

For file processing, payments, notifications, migrations, ETL, and remote API writes:

- Assign stable operation IDs and unique request keys.
- Persist intent, state transitions, result identifiers, and deduplication keys as needed.
- Distinguish `not submitted`, `submitted but not acknowledged`, `confirmed`, and `failed`; a timeout does **not** prove that a write did not occur.
- Retry only safe/idempotent actions by default. Query or reconcile remote state before replaying ambiguous writes.
- Guard against concurrent duplicate execution with appropriate locks, transactions, unique indexes, or leases.
- Define operator recovery paths, not just automated retries.

## Errors and resiliency

### Exception policy

- Validate inputs at boundaries and raise specific exceptions with actionable messages.
- Use explicit chaining (`raise NewError(...) from err`) when converting infrastructure exceptions into domain exceptions.
- Keep `except Exception` narrowly at process/request/worker boundaries when necessary to record unexpected failures, clean up, and re-raise or transition to a known failed state.
- Never swallow exceptions with `pass` or return an empty success object after an unexpected failure.
- Preserve original cause, operation ID, retryability, and external correlation/request IDs (redacted where necessary).

### Timeouts, retries, and backoff

- Set explicit connect/read/overall timeouts for network operations; respect upstream rate limits.
- Retry only classified transient failures, with bounded attempts, exponential backoff, and jitter; observe `Retry-After` when applicable.
- Do not retry validation/auth/permission failures blindly.
- Implement cancellation and cleanup; ensure files, DB connections, locks, and executors are closed using context managers.
- Give asynchronous workers explicit states such as `starting`, `preflight`, `processing`, `reconciling`, `complete`, `failed`, with heartbeat and stable identifiers where relevant.

## Performance and resource management

- Optimize correctness and clarity first; profile realistic workloads before micro-optimizing.
- Measure latency percentiles, throughput, peak memory, and allocation/copy costs—not only wall time on a tiny local fixture.
- Avoid N+1 database/API calls, unbounded in-memory reads, repeated schema parsing, quadratic data joins, and unnecessary serialization.
- Use batch APIs and streaming iterators when they reduce cost without changing error semantics.
- Close resources deterministically with `with` / `async with`.
- Limit task fan-out and queue depth; implement backpressure.
- Use caching only with defined invalidation, TTL, security scope, and measurable gain.
- Keep the implementation straightforward when benchmarks show no significant benefit from an optimization.

## Keeping the structure honest

Layering only holds if something checks it. State the dependency direction once (entry points and adapters depend on services and domain, never the reverse) and enforce it with import contracts; see [toolchain](toolchain.md#layer-boundaries-with-import-linter). Size limits for functions and modules are in [toolchain](toolchain.md#size-and-complexity).

A useful shape for anything with more than one front end:

- **Core** returns typed result objects and raises typed errors. It never prints, exits, prompts or starts a process.
- **Adapters** are the only modules that run subprocesses, open sockets, call a third-party engine or import an optional extra, and they import extras lazily. The core sees them through small `Protocol`s, so tests pass fakes.
- **Entry points** (CLI, API routes, GUI, MCP tools) hold no logic. They parse input, call the core and render the result.

One place maps errors to the outside world: exit codes for a CLI, status codes for an API, error payloads for a tool.
