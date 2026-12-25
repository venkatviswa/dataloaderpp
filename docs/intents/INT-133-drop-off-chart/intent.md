# INT-133: Drop-off chart after a load

- **Release:** 0.5.0 (traceability, MCP and test data)
- **SPEC IDs:** §5 (row lineage), §11.3 (results and reconciliation), AC-12; §2 row "Load traceability chart" (added Dec 25, 2026)
- **ADRs touched:** none
- **Size:** two to three days part-time; split into a (counts and reasons by stage: service and `dlpp trace`) and b (the chart on the Jobs page, after its mockup board is agreed)
- **Status:** parts a and b built locally, Dec 25, 2026; closes once CI runs on a push he approves (moved from the backlog into 0.5.0 by Venkat, Dec 25: "Yes, add all three", then his "Yes, send it" to the new release order and "Can you start building 0.5 meanwhile ?")
- **Mockup:** boards 37 and 38 on the mockup canvas, page "Drop-off chart (Dec 25)". Venkat, Dec 25: "Yes go as drawn" (a "Where rows went" tab on the job, bars compared with each other)

## Why

After a load the user sees how many rows Salesforce took and how many failed, but not where the rest of the file went. Rows also leave earlier: an import skips malformed lines, Prepare quarantines, skips, filters or removes duplicate rows, and Validate leaves blocked or excluded rows out of the table that is loaded. A drop-off chart accounts for every input row, stage by stage, with the reason each group left, so the user can answer "I had 10,000 rows, why are only 8,412 in Salesforce?" without adding up screens.

## Scope

Part a (this commit series):

- `core/drop_off.py` (new): contracts for a trace. Each stage (import, prepare, validate, load) has rows in, rows out and the groups of rows that left, each with a fixed reason (malformed, quarantined, skipped, filtered, deduplicated, blocked, excluded, failed, rolled back, unprocessed, unknown), the check or error code and field where there is one, and the IDs of the tables that hold those rows where one exists (a quarantine table). Any rows the stored records can't account for are counted as unexplained, never hidden.
- `application/drop_off/service.py` (new) `DropOffService`: walks from a table (or a job's plan table) back through its parent tables to the import, reading only what the workspace already keeps: import records, transform and recipe run records, validation manifests and, for an ended job, its reconciliation (INT-040). Steps of one stage in a row are added together. No call to Salesforce.
- `cli/commands/trace.py` (new): `dlpp trace TABLE` and `dlpp trace --job JOB`, with `--workspace`, `--client` and `--json`; prints each stage and its drop groups, never a value.

Part b (as drawn on boards 37 and 38):

- `ui/drop_off_view.py` (new, no Qt): turns a trace into the tab's words: a headline, an "Every row accounted for" or "N rows unexplained" chip, a strip of boxes (Read or Start, then one per stage, with "−N" between them), and the groups of rows that left, largest first within each stage. Bars compare the groups with each other (longest = the largest group) because drops are small next to the totals; the strip carries the real totals. Rows between stages that no record explains form their own group.
- `ui/drop_off_panel.py` (new): the "Where rows went" tab. Each group line has its count, a bar, its reason in words with the check or error code and field, and either one action or where the rows are kept: blocked or excluded rows open Validate, failed or rolled back rows open Review in Advisor (or say why it's off), never processed rows make a retry table.
- `ui/jobs_page.py`: the tab sits third, after Errors. `ui/jobs_view.py`: `JobsPresenter` takes an optional drop-off port and reuses the reconciliation it already built for the job. Without the port the tab says it isn't available in this window.

## Out of scope

- A chart for tables never loaded on the Data page (could follow once the Jobs page chart is agreed).
- Rows of a retry table traced back across the earlier job (the trace stops at a retry table and says so).
- Any change to how rows are counted at each stage.

## Constraints

- Privacy: counts, reason words, check and error codes, field API names and artifact IDs only; never a value or Salesforce's message text (CLI-08, ENC-06).
- Honest numbers: rows in minus the drops must equal rows out at each stage, or the difference is shown as unexplained.
- Read-only; flat memory for a 100,000 row job (reads records and the reconciliation already built for the Jobs page).
- No new library.

## Done when

- A table made by import, a recipe and a validation keep gives one stage each with the right counts and reasons; consecutive transforms add up into one Prepare stage.
- An ended job adds a Load stage from its reconciliation: committed rows out, failed grouped by error code and field, rolled back, unprocessed and unknown.
- A job that hasn't ended gives the stages before the load and says the load hasn't ended.
- `dlpp trace` prints the stages in text and JSON; no value appears in output or logs.
- The Jobs page's "Where rows went" tab shows board 37's strip, groups, bars and actions for an ended job, the running-job note for a job still loading, and says when the trace isn't available.
- Unit and CLI tests pass; full gate green before the intent closes.
