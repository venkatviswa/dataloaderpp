# INT-133: Drop-off chart after a load

- **Release:** 0.5.0 (traceability, MCP and test data)
- **SPEC IDs:** §5 (row lineage), §11.3 (results and reconciliation), AC-12; §2 row "Load traceability chart" (added Dec 25, 2026)
- **ADRs touched:** none
- **Size:** two to three days part-time; split into a (counts and reasons by stage: service and `dlpp trace`) and b (the chart on the Jobs page, after its mockup board is agreed)
- **Status:** part a in progress, Dec 25, 2026 (moved from the backlog into 0.5.0 by Venkat, Dec 25: "Yes, add all three", then his "Yes, send it" to the new release order and "Can you start building 0.5 meanwhile ?")
- **Mockup:** board to come on the mockup canvas; the chart's look waits on it

## Why

After a load the user sees how many rows Salesforce took and how many failed, but not where the rest of the file went. Rows also leave earlier: an import skips malformed lines, Prepare quarantines, skips, filters or removes duplicate rows, and Validate leaves blocked or excluded rows out of the table that is loaded. A drop-off chart accounts for every input row, stage by stage, with the reason each group left, so the user can answer "I had 10,000 rows, why are only 8,412 in Salesforce?" without adding up screens.

## Scope

Part a (this commit series):

- `core/drop_off.py` (new): contracts for a trace. Each stage (import, prepare, validate, load) has rows in, rows out and the groups of rows that left, each with a fixed reason (malformed, quarantined, skipped, filtered, deduplicated, blocked, excluded, failed, rolled back, unprocessed, unknown), the check or error code and field where there is one, and the IDs of the tables that hold those rows where one exists (a quarantine table). Any rows the stored records can't account for are counted as unexplained, never hidden.
- `application/drop_off/service.py` (new) `DropOffService`: walks from a table (or a job's plan table) back through its parent tables to the import, reading only what the workspace already keeps: import records, transform and recipe run records, validation manifests and, for an ended job, its reconciliation (INT-040). Steps of one stage in a row are added together. No call to Salesforce.
- `cli/commands/trace.py` (new): `dlpp trace TABLE` and `dlpp trace --job JOB`, with `--workspace`, `--client` and `--json`; prints each stage and its drop groups, never a value.

Part b (after the board):

- A drop-off chart on the Jobs page for an ended job (shape suggested: a waterfall of bars, one per drop group); clicking a bar opens those rows with their reason (quarantine table, validation issues, or the job's failed rows).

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
- Unit and CLI tests pass; full gate green before the intent closes.
