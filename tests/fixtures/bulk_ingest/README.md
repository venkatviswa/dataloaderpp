# Bulk 2.0 ingest fixtures (INT-038)

Synthetic answers in the shape Salesforce documents for Bulk API 2.0 ingest jobs [S20]:
the job JSON from create and status, and the three result files. Every ID, name and
email here is made up. No file came from a real org.

| File | Shape |
|---|---|
| job-open.json | a job as create returns it: state Open |
| job-complete.json | a finished job: 5 processed, 1 failed |
| success.csv | four saved rows: `sf__Id`, `sf__Created`, then the columns sent |
| failed.csv | one failed row: `sf__Id`, `sf__Error`, then the columns sent; the email has a comma and a quoted line break |
| unprocessed.csv | the header only: nothing was left unprocessed |
