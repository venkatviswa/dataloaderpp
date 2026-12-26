# Comparison with Salesforce Data Loader

This compares DataLoader++ with Salesforce's own Data Loader. The Data Loader column states only what Salesforce's [Data Loader documentation](https://developer.salesforce.com/docs/platform/data-loader-impl/guide/data-loader-intro.html) says. A dash means that documentation doesn't list the feature; it may still be possible some other way. *Not yet* marks what DataLoader++ hasn't built.

Data Loader is a mature, supported tool and is still the right choice for a quick load of a clean file into an org you know well, and for deletes. DataLoader++ is for the work around a load: preparing data, keeping clients and orgs apart, checking before sending and following up after.

## Data and preparation

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Import formats | CSV, or a database connection | CSV (delimiter guessing; UTF-8, UTF-16, cp1252, Latin-1), Excel `.xlsx`, Parquet |
| Export formats | CSV | CSV or Parquet, with a manifest |
| Clean and transform | – | 23 kinds of step with a live preview |
| Repeatable preparation | – | Recipes, exportable, run as a stream |
| Profiling | – | Built in |
| Compare two tables | – | `dlpp diff` |

## Orgs and safety

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Many clients and environments kept apart | – | Environment Manager, client-scoped workspaces |
| Org and user confirmed | – | At every connect, and again right before sending |
| Production protection | – | A production load needs a ticked "I understand this is a production load" and the plan's short code; any environment can be set to read-only; strict privacy workspaces never load to production |
| Approval tied to the exact load | – | Frozen, hashed plan approved by typing its short code |

## Mapping and checks

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Field mapping | Drag and drop; mapping files for the command line | Drag and drop with saved versions; imports Data Loader `.sdl` files and Excel mapping sheets |
| Carry record IDs between orgs | – | Translation tables |
| Checks against the target org before sending | – | Required fields, types, picklists by record type, dates, lookups |
| Load advice | – | Rule-based Load Advisor |

## Loading and results

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Operations | Insert, update, upsert, delete, hard delete (Bulk API), export and export all | Insert, update, upsert; SOQL query and export. Delete: *not yet* |
| API | SOAP API by default; Bulk API or Bulk API 2.0 when turned on in its settings | REST Collections up to and including 2,000 records, Bulk API 2.0 above, chosen automatically and shown in the plan |
| Volume | Bulk API 2.0 up to 150 million records, per its documentation | Bulk API 2.0 for large loads; no published maximum yet |
| API budget check before sending | – | Checked against the org's limits |
| Recovery after a crash | – | A job journal keeps each job's history and nothing is resent automatically; an unclear outcome is marked Unknown for you to reconcile |
| Results and retry | Success and error log files in CSV | Matched to source rows by key, errors grouped by cause, a retry table of the rows certainly not in Salesforce through a new plan and approval |
| Cancel | – | Running Bulk API 2.0 jobs |

## Platforms and tools

| Capability | Salesforce Data Loader | DataLoader++ |
|---|---|---|
| Desktop | macOS and Windows | Windows 11 x64 and macOS on Apple Silicon, from source or an unsigned preview build; signed installers at 1.0.0 |
| Command line | Batch mode, Windows only | `dlpp` on Windows, macOS and Linux, with JSON output |
| Masking and anonymization | – | The Mask step and `dlpp privacy`: find private fields, mask them with made-up values under a reviewed policy, and check the copy before it can be approved |
| License | Salesforce product | Apache 2.0, open source |

DataLoader++'s own speed measurements are in [Benchmarks](BENCHMARKS.md). They measure local preparation, not loading into Salesforce, so they aren't comparable with Data Loader's volume limit.
