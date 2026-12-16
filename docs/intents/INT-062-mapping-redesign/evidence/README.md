# INT-062 evidence

Pinned to commit eb23f5d, the INT-062 feature commit. Synthetic data only: `scripts/ui_screenshots.py --map` imports a made-up table of 120 rows (nine columns, example.com emails) and maps it to Account on the environment "Acme Synthetic / Sales / UAT", using the test suite's cached Account describe. No real org, client or record, and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/map-<skin>-<width>x<height>.png` | The Connect view for an upsert on Legacy_Key__c after Auto-suggest: source columns on the left, Salesforce fields on the right with their label and type, and an arrow per link in its status color. Tier fills two fields (Tier__c, still a suggestion to review, and Type), and the Tier to Type arrow is picked, so it is drawn thicker and the inspector shows it. The summary line, the title row with Save mapping as the one primary, and the target card sit above |
| `screenshots/map-grid-<skin>-1440x900.png` | The same mapping in the Grid tab: one row per link (Tier has two rows), the confidence in words and the status chips |
| `screenshots/map-drag-<skin>-1440x900.png` | A drag in progress: the fields searched for "type", Tier dragged toward Sub_Type__c with the dashed arrow to the pointer and the field under it marked, and the count of links the search hides |

Each skin (Standard, Dark, High contrast, Glass) is shown at 1280x800, 1440x900 and 1920x1080, plus the grid and the drag at 1440x900 (20 pictures). Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter. High contrast paints the Review chip on the warning tint, because its warning color is the text color on black. An arrow whose end is scrolled out of the list is dashed at the list's edge.
