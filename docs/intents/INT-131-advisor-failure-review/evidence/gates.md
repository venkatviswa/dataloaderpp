# INT-131 gates

Run on Dec 21, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-131 commit.

| Gate | Result |
|---|---|
| Lockfile | ok |
| ruff lint and format | ok |
| mypy strict (242 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,132 passed, 2 skipped, 5 deselected in 660 s |
| Core branch coverage | 99% (at least 90% needed); `core/failure_review.py` 98%, `core/advisor.py` 98% |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added. |

An earlier full run on Dec 21 failed one test, `tests/security/test_advisor_read_only.py::test_no_advisor_module_can_reach_a_writer`: the review service sat in `application/advisor/` and imported the jobs and plans services. The test stays as it is; the services moved to `application/jobs/failure_review.py` (see Departures), and the run above is after the move.

Local checks before the full run:

```
uv run --frozen ruff format --check src tests     619 files already formatted
uv run --frozen ruff check src tests              All checks passed!
uv run --frozen mypy src                          Success: no issues found in 242 source files
uv run --frozen lint-imports                      Contracts: 7 kept, 0 broken.
pytest tests/security tests/unit/test_failure_review.py tests/unit/test_cli_advise_failures.py \
       tests/unit/test_cli_advise.py tests/unit/test_advisor_service.py \
       tests/gui/test_advisor_failures.py tests/gui/test_shell.py tests/gui/test_settings_page.py
                                                  326 passed, 2 skipped
```

Memory: 100,000 rows with 20,000 failures in five codes group into five groups in flat memory (`test_100k_rows_with_20k_failures_in_five_codes_group_in_flat_memory`).

Screenshots, made-up data, Standard skin: `screenshots/INT-131-advisor-review-1440x900.png` (board 31, the first group's rows open), `screenshots/INT-131-load-review-in-advisor-1440x900.png` (board 32, the Load page button) and `screenshots/INT-131-settings-load-advisor-card.png` (board 32, the Settings card with the setting on and one summary kept).
