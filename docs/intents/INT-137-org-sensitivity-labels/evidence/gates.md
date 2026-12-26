# INT-137 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests, lint, format, types and import contracts: passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_sensitivity_labels.py (23).
- Owes a CI run.
