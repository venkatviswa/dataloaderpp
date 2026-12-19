# INT-122: Stream Bulk result files to disk

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** §9.3 (Bulk API 2.0 ingest and query), AC for reconciliation of every row
- **ADRs touched:** none expected
- **Size:** one to one and a half days part-time
- **Status:** done, Dec 19, 2026 (added the same day from the Bulk API 2.0 parity review; Venkat: "Add all three"). Query pages moved to INT-123; see Departures.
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
- [x] The 64 MB limit was found by reading the code, not by a run: `transport.py` refuses any answer over `MAX_REPLY_BYTES` (64 MiB), and `bulk_ingest.py` `results()` reads result files through it, while `core/bulk_ingest.py` allows `MAX_RESULT_BYTES` (512 MB). The first test in the table below proves it before any change. Proved: an 80 MB file through the real transport was refused with "Salesforce sent an answer larger than 67108864 bytes" (`evidence/red-run.md`).

## Decisions made while building

- `SalesforceHttp.download(path, out, accept=, max_bytes=)` reads the answer in 1 MiB pieces and writes each to `out`; the ceiling is set per call, and the 64 MiB cap still holds for `get`, `send` and every other answer.
- gzip is asked for on every download and unpacked piece by piece with `zlib`, each piece bounded, so a small gzip that unpacks past the ceiling stops too (a "gzip bomb" test). A broken or cut gzip stream is a read error, not a size refusal.
- Past the ceiling the download stops reading at once and raises the new `SalesforceReplyTooLargeError` (exit code: refused), which the ingest client turns into `IngestResultTooLargeError`. An error answer (not 2xx) is read short (64 KiB) and nothing is written.
- `BulkIngestClient.results(job_id, kind, dest)` writes to `dest`, a new owner-only file (mode 600, opened with O_EXCL), and returns nothing. Any failure deletes the file.
- A transport that has no streamed download (only `send`) keeps the old bounded read through the same method, so the security test's send-only fake and any other such transport work unchanged.
- The run downloads each result file into the workspace scratch folder (`JobService.result_file`), counts its rows from the file, then stores it as an artifact with `store_result_file`, which hashes it in pieces and moves it in through the workspace's staged-artifact path. Scratch is removed whatever happens.
- Ceiling for ingest results stays `MAX_RESULT_BYTES` (512 MB).

## Files that change

- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/connectors/salesforce/schema/client.py
- src/dataloaderpp/connectors/salesforce/bulk_ingest.py
- src/dataloaderpp/core/signin.py
- src/dataloaderpp/core/bulk_ingest.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/application/jobs/service.py
- src/dataloaderpp/application/jobs/bulk_ingest.py
- tests/unit/test_transport_download.py
- tests/unit/test_bulk_ingest_client.py
- tests/unit/test_bulk_ingest_run.py
- tests/unit/test_bulk_rebuild.py
- tests/unit/test_bulk_split_run.py
- tests/unit/test_cli_bulk_errors.py
- tests/unit/test_send_service.py

`client.py` gains the `BinaryOut` and `HttpDownload` protocols, `signin.py` the `SalesforceReplyTooLargeError`, `core/bulk_ingest.py` a sink that takes a path and `count_record_lines`, `journal.py` `scratch` on the job store, and `service.py` `result_file` and `store_result_file`. The four fake sinks in the last four test files write to the path they are given.

## Departures

- Query pages are not streamed here; they move to INT-123. `tests/security/test_bulk_query_read_only.py` checks that the query connector calls only `get`, `post` and `patch` on its transport, and a download method would break that check, which must not be weakened. The query client is also not wired into the app yet; INT-123 wires it and settles how its pages pass 64 MB (a query transport with its own reply cap, or Venkat's yes to change that test). The 300 MB page in Done when moves with it.
- `core/reconcile.py` and the reconciliation still read the kept files into memory once they are stored. Downloading, counting and storing a result file is flat; reconciling a very large file in pieces is left for later (not planned yet).
- `results()` writes to a path the caller gives and returns nothing, rather than returning paths.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_transport_download.py | an answer over the 64 MiB cap streams to `out`, and `get` still refuses it | no download (collection error) |
| test_transport_download.py | gzip asked for and unpacked; a plain answer still works | no download |
| test_transport_download.py | past the ceiling: TooLarge raised and reading stops; a gzip bomb stops too | no download |
| test_transport_download.py | broken or cut gzip is a read error; an error answer is read short and writes nothing; 401 refreshes once; bad paths refused | no download |
| test_bulk_ingest_client.py | results are written to `dest` with mode 600; a failed download leaves no file | `BinaryOut` missing (collection error) |
| test_bulk_ingest_client.py | an 80 MB result through the real transport is written whole | reply cap error |
| test_bulk_ingest_client.py | a send-only transport still writes the file and keeps the ceiling | (added after the change) |
| test_bulk_ingest_run.py | result files are stored from disk and leave no scratch; an unreadable file leaves no scratch | sink missing `dest` |
| test_bulk_ingest_run.py | an 80 MB (1,200,000 row) result is kept with peak memory under 50 MB | sink missing `dest` |

## Done when

- [x] A fake 80 MB success file downloads and is kept with peak memory under 50 MB in the test (the 300 MB query page moved to INT-123; reconcile stays in memory, see Departures)
- [x] Accept-Encoding: gzip sent on all Bulk result downloads (query pages: INT-123)
- [x] Full gate green (`bash scripts/check.sh`), apart from the dependency audit this workspace can't reach (`evidence/gates.md`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
