# INT-122: Stream Bulk result files and query pages to disk

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 ingest and query), AC for reconciliation of every row
- **ADRs touched:** none expected
- **Size:** one to one and a half days part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Add all three")
- **Mockup:** none (no UI change)

## Why

A large load or extract should finish and reconcile, however big the result files are. Today any Salesforce answer over 64 MB is refused, so the success file of a full 100 MB Bulk part, or a large query page, can't be read.

## Scope

- `connectors/salesforce/transport.py`: add a streaming download that writes the response body to a file in chunks, with a size ceiling per call that the caller sets (default 1 GB, the Bulk query file limit) instead of the global 64 MiB reply cap.
- Send `Accept-Encoding: gzip` on Bulk result and query page downloads, and decompress while streaming when the answer has `Content-Encoding: gzip`.
- `connectors/salesforce/bulk_ingest.py`: `results()` streams successfulResults, failedResults and unprocessedrecords to files in the job's workspace folder and returns paths, not bytes.
- `connectors/salesforce/bulk_query.py`: each page streams to a file; locator and record count headers are read as today.
- `application/jobs/bulk_ingest.py` and `core/reconcile.py`: read the three result files from disk with Polars (lazy scan), not from memory.
- `application/bulk_query/service.py`: assemble pages from files.

## Out of scope

- Parallel query pages (INT-129, 0.6.0).
- Deleting jobs at Salesforce after download (INT-128, 0.5.0).
- Any change to the 64 MiB cap for ordinary REST and Collections answers, which stays.

## Constraints

- Owner-only folders for result files (DEC-04). Result files hold record data: never log their contents.
- Memory stays flat: a 1 GB result must not be held whole in memory.
- No new libraries (gzip and http.client are in the standard library).
- Tests that must not change: the existing reconcile cases in `test_core_reconcile.py` and `test_reconcile_service.py`. Assertions that may change: the results return type in `test_bulk_ingest_client.py` (bytes to paths).

## Decisions made before starting

- Ceiling per streamed download: 1 GB for query pages, the Bulk ingest result cap stays 512 MB (`MAX_RESULT_BYTES`), both raised from the 64 MiB transport cap.
- A download that passes its ceiling stops, deletes the partial file and reports a refusal with the job ID, so the user can fetch it again later.
- gzip is asked for always; plain answers still work.

## Open questions

- [x] Did INT-119 (f955c7c, c8dca4f) change result handling for parts? No. Each part's results still come back as bytes through `BulkIngestClient.results()`, so the scope stands, and a parted load streams each part's three files.
- [ ] The 64 MB limit was found by reading the code, not by a run: `transport.py` refuses any answer over `MAX_REPLY_BYTES` (64 MiB), and `bulk_ingest.py` `results()` reads result files through it, while `core/bulk_ingest.py` allows `MAX_RESULT_BYTES` (512 MB). The first test in the table below proves it before any change.

## Files that change

- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/connectors/salesforce/bulk_query.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- src/dataloaderpp/application/bulk_query/service.py
- src/dataloaderpp/core/reconcile.py
- tests/unit/test_salesforce_transport.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_bulk_query_client.py
- tests/unit/test_bulk_query_service.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_salesforce_transport.py | a fake 80 MB answer streams to a file and its bytes match | SalesforceReplyError (over 64 MiB) |
| test_salesforce_transport.py | a gzip answer is decompressed while streaming | no stream method; Accept-Encoding not sent |
| test_salesforce_transport.py | an answer past the ceiling stops and leaves no partial file | no stream method |
| test_bulk_ingest_client.py | results() returns three file paths | returns bytes |
| test_bulk_ingest_run.py | a job whose success file is 80 MB reconciles every row | reply cap error |
| test_bulk_query_client.py | a 300 MB page streams to disk | reply cap error |

## Done when

- [ ] A fake 80 MB success file and a 300 MB query page download and reconcile with peak memory under 200 MB in the test
- [ ] Accept-Encoding: gzip sent on all Bulk result and page downloads
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
