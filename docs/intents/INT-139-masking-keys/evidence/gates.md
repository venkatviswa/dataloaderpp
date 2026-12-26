# INT-139 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests (6,538 passed, 2 skipped), lint, format, types and import contracts: passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_masking_keys.py (18),
  tests/security/test_privacy_scan_keeps_no_values.py (3).
- Owes a CI run.
