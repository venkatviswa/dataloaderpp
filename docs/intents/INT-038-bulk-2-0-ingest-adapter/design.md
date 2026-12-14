# INT-038 design: Bulk 2.0 ingest adapter

## Shape

```mermaid
flowchart LR
    C[BulkIngestRun checks: Bulk job, plan's operation, every row once, upload fits target] --> B[begin_submit: Submitting]
    B --> CR{create}
    CR -->|refused or denied| SR[submit_refused: Unknown]
    CR -->|no answer| RL[response_lost: Unknown]
    SR --> NS[collecting, every row unprocessed, Failed]
    RL --> NS
    CR -->|Open| RU[submitted: Running, Salesforce job ID]
    RU --> UP{upload}
    UP -->|any failure| AB[abort, collecting, every row unprocessed, Failed]
    UP --> CL{UploadComplete}
    CL -->|refused or denied| AB
    CL -->|no answer| ST{read job}
    ST -->|still Open| AB
    ST --> W
    CL --> W[watch with growing waits]
    W -->|wait ran out or status lost| KR[stays Running; resume later]
    W -->|JobComplete, Failed or Aborted| K[collecting: download the three files]
    K -->|a download fails| KC[stays Collecting; resume downloads only what is missing]
    K --> F[counts decide Succeeded, Partial, Failed or Unknown]
```

## Decisions

- **Nothing is processed before UploadComplete.** So every failure up to that point ends the same way: the Salesforce job is aborted (best effort; a failed abort is logged and changes nothing), every row is kept as unprocessed in our own file, and the job ends Failed. Never Unknown, because nothing can have been saved.
- **A refused create needs a new journal step.** Before this intent the only way out of Submitting without a handle was `response_lost`. A refusal is not a lost answer, so `submit_refused` (Submitting to Unknown, reason `submit_refused`) records it truthfully; the run then reconciles at once. No state or transition changed.
- **An unanswered UploadComplete is read, not resent.** One status read decides: still Open means Salesforce never started, so the job is aborted; anything else is watched like an answered close.
- **Waiting never aborts.** When the wait runs out (`bulk_ingest_still_running`) or a status read gets no answer, the job stays Running with its Salesforce job ID. `resume` reads the job and carries on. Aborting a job because this app stopped waiting would throw away work Salesforce may be finishing.
- **Result files kept exactly as sent.** The success, failure and unprocessed files are stored byte for byte as restricted artifacts; their record counts (CSV-aware, so a quoted line break is one record) decide the outcome through INT-036's `outcome()`. A file with no records is not stored. Matching rows back to input rows is INT-040.
- **Resume never stores a file twice.** A collection that stops halfway leaves the job Collecting; `resume` downloads only the kinds not yet in the journal.
- **One job per plan.** An upload larger than one job takes (100 MB) is refused before anything is sent. Splitting a plan across several Bulk jobs is in the backlog.
- **The result size cap sits on the client.** The intent lists the largest result file under the policy; only the client reads result files, so it takes `max_result_bytes` (default 512 MiB) and the policy holds the waits only.
- **Line endings are checked outside quoted values.** A value may hold a line break; the check strips quoted values first, so a CRLF file with a quoted LF passes and an LF file with a stray CR line break is refused.

## Interfaces

- `core/bulk_ingest.py`: `IngestTarget.from_properties(dict)` and `.properties()`, `IngestJob`, `IngestJobState`, `IngestUpload`, `IngestPolicy` (first 2 s, longest 30 s, timeout one hour), `ingest_delays`, `check_upload`, `count_records`, `BulkIngestSink`, `MAX_UPLOAD_BYTES`, `MAX_RESULT_BYTES` (512 MiB), and the errors `bulk_ingest_input_invalid`, `bulk_ingest_refused`, `bulk_ingest_access_denied`, `bulk_ingest_no_answer`, `bulk_ingest_result_too_large`, `bulk_ingest_still_running`.
- `connectors/salesforce/bulk_ingest.py`: `BulkIngestClient(http: HttpWrite, api_version, *, max_result_bytes)`.
- `application/jobs/bulk_ingest.py`: `BulkIngestRun(jobs, plans, sink, *, policy, sleep, clock, logger)` with `run(...)` and `resume(...)`, returning `IngestRunResult(job, succeeded, failed, unprocessed, remote_job_id, remote_state, stopped_by)`.
- `JobService.submit_refused` and `JobReason.SUBMIT_REFUSED`.

## Not here

Matching result rows to input rows, the error workbench and retry (INT-040); several Bulk jobs for one plan (backlog); user cancel (INT-045, Jobs screen); delete and hard delete (V1); the real transport and `dlpp run` (INT-021, INT-045).
