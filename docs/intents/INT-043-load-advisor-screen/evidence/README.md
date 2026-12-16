# INT-043 evidence

Pinned to commit ee557ec, the INT-043 feature commit. Synthetic names only (Northwind, Sales, UAT, a made-up 00Dsynthetic01 org ID in tests); no real org, token, client or record value. No live Salesforce call: describes and limits are fakes.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/advisor-*.png` | Insert 200 Account (typed) and update 500 Contact (measured from a workspace table) into Northwind › Sales › UAT, as a schema snapshot: the scenario rows, counts line, target and snapshot checkbox, then the advice with state, section and citation per line, the Not checked box and the exports, in Standard, Dark, High contrast and Glass |
