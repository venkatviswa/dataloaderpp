# Bulk 2.0 query fixtures (INT-039)

Hand-written, synthetic. Shapes follow Salesforce's Bulk API 2.0 query job answers; every ID, name and value is made up.

- `job-created.json`: the answer to creating a query job.
- `job-complete.json`: a finished job with 5 records processed.
- `page-1.csv`, `page-2.csv`: two result pages of the same job (3 and 2 records), each with the header row, as Salesforce sends them.
