# INT-060 evidence

Pinned to commit 7f02895, the INT-060 feature commit. Synthetic data only: `scripts/ui_screenshots.py --query` opens a production environment named "Acme Synthetic / Sales / PROD" over a scripted reader (250 made-up accounts, IDs starting 001SYNTH, every other state null) and the repository's fixture schema (Account, AccountHistory, Case and Synthetic_Widget__c), under client "Acme Synthetic". The org ID in the banner is the test suite's made-up one. No real org, client or record and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/query-<skin>-<width>x<height>.png` | The SOQL workbench after a run: the title row with the Production and Read-only chips and the history; the read-only card on the warning tint; Account open in the explorer; a six-line query with line numbers and colored keywords, strings, numbers and a `LAST_N_DAYS:90` date; the results with two rows picked, Copy, Open as dataset and Export; the inspector with the last run's facts; the Context pane stepped aside. At 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass (12 pictures) |

Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter and the system's monospace font. High contrast draws numbers and dates in gray, because its amber can't keep 7:1 on black.
