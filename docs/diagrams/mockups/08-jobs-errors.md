# Mockup 08: Jobs and Errors (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 08 of 11). Venkat approved it as drawn on Dec 14, together with screens 04 to 10. Built in INT-042.

Size 1280 × 800, Standard skin, synthetic data (Northwind contacts, a made-up org ID).

## Regions

- **Header:** Activity (N running) beside Help.
- **Jobs list (left):** one line per job with its environment, a state symbol and words (↻ Running, ⚠ Partial, ✓ Succeeded, ? Unknown with "app closed mid-job", ■ Cancel requested) and when it started; a filter; the note "Closing DataLoader++ doesn't stop jobs already sent to Salesforce. Reopen to see their outcome."
- **The selected job:** title and state, API and all-or-nothing, Open run folder and Cancel job; Target, Org ID, a short plan hash and how it was approved.
- **Five tiles:** Rows in plan, Committed, Failed, Excluded before run, Unknown, and the line "a + b + c + d = total. Every row is accounted for."
- **Errors:** Error, Rows, What it usually means, and View for each code; "Error rows are logged without field values. Reveal values for this job (stays on this computer)."; Create retry plan for N rows…; the results retention warning.
- **Status bar:** workers polling, the verified environment, API calls today, "A retry is a new plan that you review and approve".

## As built in INT-042

- List, filter, closing note, header, tiles, accounting line, error table and reveal as drawn. The jobs in the window come from the job services; nothing in the window starts a job yet (`dlpp run` and the window's Run come later).
- "Excluded before run" reads "Not sent": excluded rows never reach a plan, so the tile counts planned rows that were never sent.
- Selecting an error fills the rows table below it (Row, Values "Hidden") instead of a View button per line; the selected error's meaning is written in full under the table.
- Reveal asks once per job, shows at most 200 rows from the plan table on this computer and logs counts only.
- "Create retry plan…" reads "Create retry table…": it makes a new table of the failed rows; plan and approve it as any other.
- Cancel job shows only for a running Bulk job; Collections jobs can't be cancelled mid-send.
- Open run folder and the API-calls count are not built (backlog).
- Activity counts live jobs and opens Jobs.
