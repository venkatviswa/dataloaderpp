# INT-128 gates

Local run, Dec 26, 2026, branch build/0.6.0, `scripts/check.sh`:

- Tests: 6,672 passed, 2 skipped. Lint, format, types, import contracts (9 kept) and the
  secret scan passed.
- Dependency audit: not run locally (the audit service is not reachable from this
  workspace); CI runs it.
- New tests: 8 in test_bulk_ingest_run.py (delete after the files are kept, never before;
  setting off; a failed delete is a warning; a halfway collection deletes only on resume;
  an aborted job is deleted; a failed abort and a refused create are not), 3 in
  test_bulk_ingest_client.py, and test_delete_job_data_setting.py (7, the setting and the
  strict workspace rule).
- No red run was saved before the change (the tests were written alongside it).
- Owes a CI run.
