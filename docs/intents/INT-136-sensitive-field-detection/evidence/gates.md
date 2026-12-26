# INT-136 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,450 passed, 2 skipped; the one failure (a new error code with no exit code)
  was fixed, and the exit-code and privacy tests then passed (57).
- Lint, format, types and import contracts: passed (9 contracts kept).
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_privacy_detection.py (32), tests/unit/test_detection_service.py (6).
- Owes a CI run.
