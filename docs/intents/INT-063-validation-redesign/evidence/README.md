# INT-063 evidence

Pinned to the INT-063 feature commit. Synthetic data only: `scripts/ui_screenshots.py --validate` imports a made-up table of 240 rows (example.com emails, a few planted problems: a repeated key, blank names, "n/a" in a number column, too many decimals, a value off the pick list and parent keys that the cache can't find), maps it to Account on the environment "Acme Synthetic / Sales / UAT" with the test suite's cached Account describe, and runs the local checks. No real org, client or record, and no Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test runs before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/validate-<skin>-<width>x<height>.png` | The Validate page after a run: the title row with Run checks as the one primary; the table and mapping card with the verdict chip; four tiles (194 ready, 27 with a warning, 7 blocked, 12 not checked) with their shares; the quality bar; the issue navigator (6 checks on 5 fields) with "Not a number" picked; and the affected rows with the "n/a" cells washed red, above Fix in Prepare, Exclude affected rows, Put rows back and Export issue rows |

Each skin (Standard, Dark, High contrast, Glass) is shown at 1280x800, 1440x900 and 1920x1080 (12 pictures). Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter. The Context pane steps aside on this page, as on Map.
