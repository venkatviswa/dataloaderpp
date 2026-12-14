# INT-037 design: REST Collections adapter

## Shape

```mermaid
flowchart LR
    C[CollectionsRun checks: Collections job, plan's operation, every row once] --> B[begin_submit: Submitting]
    B --> L{each request in turn}
    L -->|answered| L
    L -->|refused or access denied| R[rows failed with the code, the rest unprocessed]
    L -->|outcome unknown| U[response_lost: Unknown]
    L -->|all done| H[submitted: Running, local handle]
    R --> H
    H --> K[collecting]
    U --> K2[collecting: reconcile started]
    K --> F[result files, finish: Succeeded, Partial or Failed]
    K2 --> F2[known rows kept, finish: counts short, so Unknown]
```

## Decisions

- **The body is read back before sending.** `sent_ids` checks the serializer's JSON (INT-034) against the target: `allOrNone` present and equal to the plan's setting, one record per row, every record of the target object, an `Id` on each update and none on an insert, an external ID value on each upsert. A body built for anything else raises `collections_input_invalid` and nothing is sent.
- **Answers matched by position, guarded.** Salesforce returns Collections results in request order and an insert has no other key, so entry *n* belongs to row *n*. The answer must have exactly as many entries as records; an update's returned ID must match the ID sent (first 15 characters, so a 15-character ID sent matches the 18-character ID returned). Anything else is unknown.
- **Three definite outcomes per record.** `committed` (ID kept, and `created` for upsert), `failed` (its errors), and `rolled_back` when its only error is `ALL_OR_NONE_OPERATION_ROLLED_BACK`. An all-or-none failure answered as HTTP 400 with per-record entries is read the same way.
- **Doubt is never a failure.** A network error or timeout (`OSError` from the transport), a 5xx, a redirect or a 2xx answer that cannot be read raises `collections_outcome_unknown`: Salesforce may have saved the records. A 401 or 403 is `collections_access_denied` and another 4xx is `collections_refused` with Salesforce's error code only; both mean nothing in that request was saved.
- **Submitting while sending.** Collections is synchronous and gives no handle, so the job stays in Submitting until the last request is answered, then records the local handle `rest-<job id>`. A crash while sending leaves Submitting, which recovery turns into Unknown (INT-036).
- **Stop at the first problem.** A refusal will repeat for every request and a lost answer leaves the org in doubt, so the run stops. Rows of a refused request are failed with its code; rows never sent are unprocessed; rows of a lost request appear in no result file, so the counts fall short and the job ends Unknown for INT-040 to reconcile.
- **Messages only in result files.** Salesforce messages can repeat a value (for example a duplicate email). They are cleaned (control characters to spaces, 2,000 characters at most) and kept in the failure file, a restricted artifact. Logs carry the job ID, request number, counts and error codes.

## Not here

Bulk 2.0 (INT-038), reconciliation and retry (INT-040), `dlpp run` and the real transport (INT-045, INT-021), delete (V1).
