# Anti-patterns and preferred replacements

A quick lookup table. Each row is explained in the file that owns the topic.

| Anti-pattern | Preferred replacement |
|---|---|
| Coding first and adding tests at the end | RED → GREEN → REFACTOR → VERIFY |
| `pip install ...` within a `uv` project | `uv add ...`, `uv sync --locked`, `uv run ...` |
| Assuming forward types require quoted names | Native Python 3.14 deferred annotations |
| Reading arbitrary `__annotations__` internals | `annotationlib.get_annotations()` for trusted introspection |
| Assuming t-strings sanitize values | Context-aware renderer or bound parameters |
| Floating-point money | `Decimal` with explicit rounding contract |
| Catch-all exception returning success | Specific handling; preserve cause; fail transparently |
| Pydantic used as an HTML/SQL sanitizer | Use Pydantic for structure; context-specific escaping/bound parameters for security |
| Configuration read throughout modules | One `pydantic-settings` boundary; inject immutable validated settings |
| HTTP requests in business logic with no timeouts | Inject HTTPX client with bounded timeouts and offline transport tests |
| Rich used as production telemetry | Rich for humans, structured logs + optional OTel for operations |
| Calling Typer CLI handlers from PySide6 button callbacks | Shared typed use cases called from independent CLI/GUI adapters |
| Blocking the Qt GUI event loop with I/O or large data jobs | Background worker + queued signals, progress/cancel and safe shutdown |
| Writing Qt widgets from worker threads | `@Slot` receivers with GUI thread affinity |
| Treating a wheel as a Windows desktop installer | Native `pyside6-deploy`/approved packager and platform smoke tests |
| Logging structlog context without configuration | Explicit `merge_contextvars`, request/job binding and cleanup |
| Dependency change without audit | `uv lock --check`, inspect tree, `uv audit` and triage |
| Installing every optional engineering tool | Choose one project profile and justify each dependency |
| Infinite retries after API timeout | Bounded retry plus idempotency/reconciliation |
| Hardcoded secrets and production IDs | Approved config/secret store and environment gates |
| Global mutable remote client in domain code | Typed gateway/protocol and dependency injection |
| Testing with real production side effects | Fakes for unit tests; explicit sandbox-only gates |
| Using concurrency because it is new | Profile and choose the correct execution model |
| Adding a dependency for a stdlib triviality | Evaluate the standard library first |
| Forcing a green build by deleting tests | Reproduce/fix root cause, preserve regression coverage |
| Unqualified “tests pass” statement | Report exact commands, counts, environment, and exclusions |
| Bare `# noqa`, `# type: ignore` or `--no-verify` to get to green | Fix the cause, or a coded, explained, narrow suppression |
| Retrying the same failing fix a fourth time | Stop, report what was tried, and ask |
| A layering rule that lives only in prose | An import contract that fails the build |
| Exit code 1 for every kind of failure | Findings 1, usage 2, refused 3, internal 4 |
| Logs and progress on stdout | Result on stdout, diagnostics on stderr, `--json` for machines |
| A `print` in a stdio MCP server | Protocol on stdout only; log to stderr |
| A tool argument that selects the tenant, root or database | Scope fixed at startup; arguments only narrow it |
| Treating retrieved text or model output as instructions | Label it as data; validate before acting |
| A library without `py.typed` | Ship the marker; test with a consumer snippet |
| Copying an action or tool version from memory | Check the release, pin it, record the date |
