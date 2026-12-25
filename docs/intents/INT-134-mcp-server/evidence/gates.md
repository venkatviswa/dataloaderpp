# INT-134 gates

Run on Dec 25, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-134 commit.

| Gate | Result |
|---|---|
| Lockfile | ok (mcp-types 2.4.1 added; nothing else new) |
| ruff lint and format | ok |
| mypy strict (252 files) | ok, no issues |
| Import contracts (8) | ok, all kept, with the new one: only `cli.mcp` imports `mcp_types` |
| Tests with coverage | 6,335 passed, 2 skipped, 5 deselected in 666 s |
| Core branch coverage | at least 90% needed; ok |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI, and this intent adds a dependency (mcp-types), so the CI audit must pass before the intent closes. |

Still owed: a CI run on Windows and macOS (including the preview build, which bundles `mcp_types` into `dlpp`), after a push Venkat approves.
