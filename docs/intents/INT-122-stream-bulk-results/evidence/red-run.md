# INT-122 red run

Dec 19, 2026. The open question in the intent asked for proof of the 64 MiB limit before any change. A short script built a made-up 80 MB success file (one synthetic Contact row repeated) and handed it to the real `SalesforceHttp` through the fake connection factory the sign-in tests use, then asked `BulkIngestClient.results()` for it, as the source stood after INT-121:

```
SalesforceReplyError: Salesforce sent an answer larger than 67108864 bytes, so it was not read.
```

So a full Bulk part's success file could not be read, although `core/bulk_ingest.py` allows 512 MB (`MAX_RESULT_BYTES`).

The tests below were then written first and run against that same source.

`tests/unit/test_transport_download.py` stopped at collection, because the transport had no streamed download (the file imports `DOWNLOAD_CHUNK_BYTES` and `download`):

```
ERROR tests/unit/test_transport_download.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
```

`tests/unit/test_bulk_ingest_client.py` stopped at collection too:

```
E   ImportError: cannot import name 'BinaryOut' from 'dataloaderpp.connectors.salesforce.schema.client'
ERROR tests/unit/test_bulk_ingest_client.py
```

`tests/unit/test_bulk_ingest_run.py` failed in every test that keeps a result file, because the sink still returned bytes:

```
E           TypeError: StreamingSink.results() missing 1 required positional argument: 'dest'
FAILED tests/unit/test_bulk_ingest_run.py::test_partial_job_keeps_salesforce_files
FAILED tests/unit/test_bulk_ingest_run.py::test_result_files_are_stored_from_disk_and_leave_no_scratch
FAILED tests/unit/test_bulk_ingest_run.py::test_an_unreadable_result_file_leaves_no_scratch
FAILED tests/unit/test_bulk_ingest_run.py::test_an_80_mb_result_file_is_kept_with_flat_memory
4 failed, 35 deselected in 1.35s
```

After the change, the fake sinks in five unit files (`test_bulk_rebuild`, `test_bulk_split_run`, `test_cli_bulk_errors`, `test_bulk_ingest_run`, `test_send_service`) write their file to the path they are given; what they return is unchanged. `tests/security/test_bulk_ingest_no_values.py` uses a transport that only sends whole answers, so the client keeps the old bounded read for such a transport; that file did not change.
