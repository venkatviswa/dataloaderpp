# INT-145 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,627 passed, 2 skipped, 1 failed: the Help copy of docs/CLI_GUIDE.md was stale
  after the new Mask row. Copied with `scripts/copy_help_docs.py`; tests/gui/test_help_menu.py,
  test_cli_coverage.py and test_cli_exit_codes.py then passed (39).
- Lint, format, types, import contracts (9 kept) and the secret scan passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: tests/unit/test_cli_privacy.py (8).
- Owes a CI run.
