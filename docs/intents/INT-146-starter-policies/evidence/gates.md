# INT-146 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,653 passed, 2 skipped. Lint, format, types, import contracts (9 kept) and the
  secret scan passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_privacy_starters.py (23) and 2 in test_cli_privacy.py
  (a draft policy can't approve; starter list and copy).
- The wheel built by `uv build` holds the five starter files.
- Owes a CI run.
