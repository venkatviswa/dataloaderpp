# INT-002 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, uv 0.11.32, Dec 13, 2026, at commit 9699fef. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 67 passed, 2 skipped (no IPv6 here; the headless-only check). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy, see Known issues). The spike group was not installed here; its packages ran only in CI.

GitHub Actions at commit 9699fef, Dec 13, 2026:

| Run | Job | Result |
|---|---|---|
| Gate 49115833018 | Full gate, windows-latest and macos-latest | Green, 11 of 11 gates, dependency audit included |
| Gate 49115833018 | Headless CLI without PySide6, ubuntu-latest and windows-latest | Green |
| Spike packaging 49115833013 | windows-latest and macos-latest | Green; results in `spike.md` |

The first spike run, 49115587836 at commit 2630d08, failed the probe on both targets because DuckDB 2.0 removed `Relation.fetchone()`. The tests were changed first (second red run in `red-run.md`), then the probe.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The spike code lives in `spikes/int002/`, outside `src/`, so mypy does not check it; ruff does. It is throwaway, and INT-046 replaces the workflow.
- [Security] The spike workflow has read-only permissions and no secrets; it uploads only the two JSON reports.
- [Bugs] `smoke_bundle.py` trusts the window's exit code and marker; a window that hangs is caught by the two-minute timeout as a failed run, not a pass.
