# INT-066 evidence

Pinned to commit bf7fdcd. Synthetic data only: the send tests reuse the Quick Load test workbench (two made-up Account rows), and fake Collections and Bulk sinks stand in for Salesforce. No live Salesforce call and no screenshots: the window's Run button was already drawn by INT-044 part 2; this intent gives it a runner. Venkat's own live run is INT-046.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
