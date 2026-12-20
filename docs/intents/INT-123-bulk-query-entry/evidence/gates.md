# INT-123 gate run

Cloud workspace, Linux x86_64, CPython 3.14, Dec 20, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` on the INT-123 change, the commit named in the intent ledger. It passed 10 of 11 gates. Tests: 5,993 passed, 2 skipped, 5 deselected. Core branch coverage 99%. ruff, mypy strict, import contracts (7 kept, 0 broken), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. An earlier run on the same change caught the in-app copy of the CLI guide out of date; it was refreshed before this run.

Scope check: 36 changed, 0 out of scope. Secret scan of the staged files: 0 findings.

GitHub Actions: owed until Venkat says yes to a push. Listed on docs/delivery/ci-owed.md.

No new library. Synthetic data only. No Salesforce call: every Bulk query job and REST query in the tests is a scripted fake.

## Checked by

- The tests in the TEST_PLAN row for INT-123, and the red run in `red-run.md`.
- All of `tests/security` passed unchanged, including `test_bulk_query_read_only.py`: the query client still calls only `get`, `post` and `patch`; its larger page ceiling comes from a copy of the transport with its own reply cap.
- `test_query_page_size.py` reads a 300 MB synthetic page through the query client's transport while the shared transport still refuses an answer over 64 MiB.
- `test_cli_query.py` checks that `dlpp query --bulk` sends exactly one request that writes (the job create) and that a plain run and a refused Bulk query send none.
- The existing cases in `test_bulk_query_client.py`, `test_bulk_query_service.py`, `test_soql_workbench.py` and the Query page's GUI tests are unchanged and pass.
- Screenshots in `screenshots/`, drawn with a one-off script outside the repository over made-up data at 1,440 × 900: the Run as Bulk job panel (board 26) and the running card and the done result (board 27), each in Standard and Dark, and the refused panel in Standard.
