# INT-127 and INT-132 gates

Run on Dec 22, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree for both intents (local branch build/0.5.0-bulk-recovery).

| Gate | Result |
|---|---|
| Lockfile | ok |
| ruff lint and format | ok |
| mypy strict (243 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,182 passed, 1 failed, 2 skipped, 5 deselected in 633 s (see below) |
| Core branch coverage | 99% (at least 90% needed); `core/journal.py` 99%, `core/preferences.py` 100% |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added. |

The one failure was `tests/unit/test_gui_test_rules.py::test_gui_tests_never_wait_on_time`: a new GUI test waited a fixed 200 ms to show that nothing starts with the setting off. The rule stays as it is; the test now checks that no watch is running right after the page opens, since a watch can only start from `show_workspace` itself. A full test run after that fix and a docstring line in `bulk_ingest.py`:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -m "not live and not benchmark" -q --tb=short
6183 passed, 2 skipped, 5 deselected in 740.66s (0:12:20)
```

The first gate run on Dec 22 stopped before any test because Qt had no display; the run above sets `QT_QPA_PLATFORM=offscreen`, as every local gate run does.

Each step of a Bulk run is covered by a crash test (Venkat's ask with "Mark as not sent"):

| Crash point | What reopening does | Test |
|---|---|---|
| Before the create call, or the create got no answer or was refused | rows marked not sent, nothing read or sent | test_bulk_not_sent.py |
| After the job ID is saved, before or during the upload | watched: Salesforce still Open, so the job is aborted with every row not sent | test_bulk_keep_watching.py |
| After the upload is closed | watched to its end; one create and one upload in all | test_bulk_keep_watching.py |
| While collecting results | the files not yet kept are downloaded | test_bulk_keep_watching.py |
| A split load, before a part's upload | that part's rows marked not sent; the plan's job finished from its parts | test_bulk_not_sent.py, test_bulk_keep_watching.py |
| While marking a job not sent | the next open finishes it, with no second file | test_bulk_not_sent.py |
| A REST Collections job | left Unknown | test_bulk_not_sent.py, test_cli_job_resume.py |

The job ID write is checked to be committed before the upload, with the journal's SQLite on full sync (test_bulk_not_sent.py).
