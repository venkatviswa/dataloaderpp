# INT-140 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,577 passed, 2 skipped, 1 failed. The failure was the new service test: its
  planted value "111" also appeared inside a log timestamp. The planted values are now
  distinctive ("S-111-A"); tests/unit/test_masking_strategies.py then passed three runs
  in a row. Lint, format, types and import contracts passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_masking_strategies.py (39), one more test in
  tests/security/test_privacy_scan_keeps_no_values.py.
- Owes a CI run.
