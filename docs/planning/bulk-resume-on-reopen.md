# Keep watching a Bulk job after the app is closed and reopened (design note)

December 15, 2026. Backlog item, not in INT-066 (Venkat: "Let's think through this. May be have in backlog"). Nothing here is built.

## What happens today

- Closing the app never cancels a Bulk 2.0 job; it keeps running at Salesforce.
- The job journal records the Salesforce job ID before the upload (INT-038), so the job can be found again.
- When the Jobs page first opens a workspace it calls `JobService.recover`: a job left Submitting becomes Unknown (never sent again), and Running or Collecting jobs are listed as to resume or reconcile. A job another run holds the run lock on is left alone (INT-066).
- `BulkIngestRun.resume` can poll a Running job and collect its results, and finish a collection that stopped halfway.
- Missing: nothing in the window or the CLI calls `resume`. A reopened Bulk job is listed but nobody watches it.

## Proposal

1. **Jobs page.** A recovered Bulk job shows as "Running at Salesforce, not watched" with the time it was last seen and a **Keep watching** button. Pressing it signs in to the plan's target (same profile, binding checked against the org ID before any call), then runs `resume` on the page's worker under the run lock. Nothing is sent again; `resume` only polls and downloads.
2. **Automatic option.** A preference (off by default) to resume automatically when the target's sign-in still works without a browser (stored refresh token or a delegated `sf` login). With a browser sign-in needed, the page waits for the press.
3. **CLI.** `dlpp job resume <job>` does the same in a terminal, with the documented exit codes (0 done, 20 partial, 21 unknown).
4. **Sign-in on reopen.** Delegated `sf` logins refresh themselves; ECA PKCE uses the refresh token in the keyring. If refresh fails, the page asks to sign in again and keeps the job listed. A different org ID stops it, as everywhere.
5. **Salesforce's retention.** Salesforce deletes finished Bulk job results after a while (the Jobs page says 7 days). The row shows how long is left since the job finished; past that, results are marked as no longer available at Salesforce and reconciliation falls back to a read of the target records.
6. **Unknown jobs.** A job left Submitting with no Salesforce job ID stays Unknown and is never resubmitted; the existing reconcile path checks what landed.

## Tests (GUI-04 close and reopen)

- Start a Bulk job against a fake transport, stop the window while the job is polling, open a new window over the same data folder: the Jobs page lists the job as not watched; Keep watching collects the results; the fake saw exactly one create-job and one upload.
- The same with a REST Collections job closed while Submitting: it becomes Unknown and nothing is sent again.
- Refresh token refused on reopen: the job stays listed and the page asks to sign in.
- A `dlpp run` still holding the run lock: the window leaves the job alone.

## When

SPEC GUI-04 lists "cancel, retry, close and reopen during a job with no duplicate submission" as P0 for 0.4.0. The no-duplicate part holds today (recovery never resends); keeping a reopened Bulk job watched is what is missing. Venkat decides whether it goes in before the 0.4.0 tag.
