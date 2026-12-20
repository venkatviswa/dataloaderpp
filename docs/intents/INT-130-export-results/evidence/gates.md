# INT-130 gates

Run on Dec 20, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-130 commit.

| Gate | Result |
|---|---|
| Lockfile | ok |
| ruff lint and format | ok |
| mypy strict (238 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,081 passed, 1 failed (below), 2 skipped, 5 deselected in 515 s |
| Core branch coverage | 99% (at least 90% needed); `core/result_export.py` 100% |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added. |

The one failure was `tests/gui/test_help_menu.py::test_the_bundled_guide_matches_the_docs`: docs/FEATURES.md changed after the bundled copy was refreshed. `scripts/copy_help_docs.py` was run again and the help menu tests pass (15 passed); nothing else changed after the run.

Local checks on the INT-130 files, before the full run:

```
uv run --frozen ruff format --check src tests     611 files already formatted
uv run --frozen ruff check src tests              All checks passed!
uv run --frozen mypy                              Success: no issues found in 238 source files
uv run --frozen lint-imports                      Contracts: 7 kept, 0 broken.
pytest tests/unit/test_result_export.py tests/unit/test_cli_jobs.py tests/unit/test_cli_bulk_errors.py \
       tests/security/test_result_export_no_values.py tests/gui/test_jobs_page.py
```

Memory: a 100,000 row × 300 column failures CSV peaks under 50 MB of Python memory (1.4 s); a workbook written in 12 batches peaks under 20 MB. The synthetic 100,000 row Bulk job with 80,000 successes and 20,000 failures saves both files in 5 s.
