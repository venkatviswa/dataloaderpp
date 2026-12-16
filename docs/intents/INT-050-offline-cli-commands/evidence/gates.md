# INT-050 gate run

Code in one commit: 0845f44. Cloud workspace, Linux x86_64, CPython 3.14.6, Polars 2.2.0, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,316 passed, 2 skipped. mypy strict, ruff, import contracts and core branch coverage (core/diffs.py and core/validation.py 100%) green; engines/diff.py and application/diffs 100%, the six command files 92% to 100% from their own tests. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The new tests and the workspace CLI tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows).

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-050 is listed in docs/delivery/ci-owed.md.

## Done when

- The six commands run offline in text and `--json` with the ADR-0020 codes: `tests/unit/test_cli_offline.py` (31 cases), including exit 1 for an invalid recipe, 3 for refusals, 10 for a blocked recipe and 14 for an unauthorized skip.
- The same scenario through the services and the CLI gives identical table and export bytes and the same counts: `tests/unit/test_cli_parity.py`.
- Linux CI: owed (docs/delivery/ci-owed.md).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] CLI-15 also names mappings, policies, load settings and translation-table overrides; `--kind` has only `recipe` until those files exist. A command to list a workspace's artifacts and `dlpp recipe save` are on the backlog.
- [Security] The terminal shows IDs, counts, column names, hashes, problem locations and the paths the user typed. Profile values stay in the stored profile. An unknown option value is echoed by Typer through the existing scrubbed message.
- [Bugs] A diff refuses a table whose lineage is missing, repeated or null rather than guessing a match; no current step makes one.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
