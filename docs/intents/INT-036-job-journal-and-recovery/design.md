# INT-036 design: job journal and recovery

## Shape

```mermaid
flowchart LR
    A[PlanService.require_approved] --> S[JobService.start: Approved]
    S --> B[begin_submit: Submitting, written before any request]
    B --> R[submitted: Running with the remote handle]
    B --> U[response_lost: Unknown]
    R --> C[collecting]
    R --> X[request_cancel] --> C
    X --> U
    U --> C2[collecting: reconcile]
    C --> F[finish: Succeeded, Partial, Failed or Unknown from the counts]
    C2 --> F
```

## Decisions

- **Append-only events.** `jobs` holds what a job runs (plan, hash, approval, API, expected count); `job_events` holds one row per step, numbered from 1 per job. The current job is the last event. An event must take the next number inside a `BEGIN IMMEDIATE` transaction, so a second process trying the same step gets `job_conflict` and writes nothing.
- **Write before acting.** Adapters call `begin_submit` before sending and `submitted` once they hold Salesforce's handle. If the process dies in between, the journal says Submitting with no handle, and `recover` turns that into Unknown with reason `interrupted`.
- **One submission, ever.** `begin_submit` works only when the job's single event is Approved. The journal refuses every move out of Succeeded, Partial and Failed, even the Partial and Failed to Draft arrows of §11.2: those mean "make a new retry plan" (INT-040), which gets its own approval and its own job.
- **Outcome from counts.** `outcome(expected, succeeded, failed, unprocessed)` gives Succeeded only when every expected record committed, and Unknown whenever the three counts do not add up to the expected count. An Unknown job can be reconciled (Collecting again), never resubmitted.
- **Result files under the interim rule.** `store_result` works only while Collecting. It keeps the file as a `RAW_RESTRICTED` artifact whose parent is the plan's artifact, through `WorkspaceService.add_artifact`: owner-only folder, read-only file, client-scoped, removed by delete-on-close. `job_results` links the artifact ID, kind and row count to the job. Full encryption waits for DEC-04 before 1.0.
- **Recovery is read-mostly.** `recover` writes only the Submitting to Unknown events and lists Running, CancelRequested and Collecting jobs for monitoring and Unknown jobs for reconciliation. A second `recover` writes nothing new.

## Not here

The adapters (INT-037, INT-038), result matching and retry plans (INT-040), and `dlpp run` (INT-045).
