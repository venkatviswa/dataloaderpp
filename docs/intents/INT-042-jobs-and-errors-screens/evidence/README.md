# INT-042 evidence

Pinned to commit f8a36a1, the INT-042 feature commit. Synthetic names only (Acme, Acme Corp, Acme UAT, a made-up 00D5g00000ABCDE org ID); no real org, token, client or record value. No live Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/jobs-*.png` | Jobs with three jobs (Running Bulk, Partial 3 of 5, Unknown) and the Partial job selected: header, tiles, errors with their meaning, hidden row values and Create retry table, in Standard, Dark, High contrast and Glass |
| `screenshots/jobs-unknown-standard.png` | A Collections job interrupted by closing the app: "Unknown, app closed mid-job", 5 rows unknown, nothing sent again |

The jobs come from the job services in a test, because nothing in the window starts a job yet.
