# INT-143 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,620 passed, 2 skipped. Lint, format, types and import contracts (9 kept)
  passed.
- Secret scan: the gate run was started without the repository's safe-directory setting,
  so `git ls-files` failed there; run again on its own: `--tracked` and `--staged` both
  0 findings.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_strict_release.py (13).
- Owes a CI run.
