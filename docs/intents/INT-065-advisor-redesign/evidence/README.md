# INT-065 evidence

Pinned to commit `a0bade6`. Synthetic data only: `scripts/ui_screenshots.py --advisor` asks for advice on a made-up two-object load (Account 12,000 and Contact 48,000, both upsert) against the fake environment "Northwind / Sales / UAT" with the test suite's schema snapshot. No real org, client or record, and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/advisor-<skin>-<width>x<height>.png` | The Advisor page: the title row with the mark, "Rule-based advice · nothing is written to Salesforce" and Get advice as the one primary; Describe the load on the left; on the right the heading with the mode chip and summary, the decision summary (execution order with its note, the API per object, estimated requests and Bulk batches, blocking issues, warning categories), then 01 Load order, 02 API recommendation with its table and 03 Risks, each with its chip |
| `screenshots/advisor-rules-<skin>-1280x800.png` | The same page with every card's Show rule IDs pressed: each line with the rules it cites |

Each skin (Standard, Dark, High contrast, Glass) is shown at 1280x800, 1440x900 and 1920x1080, plus the rule IDs at 1280x800 (16 pictures). Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter. The Context pane steps aside on this page, as on Map, Validate and Jobs.
