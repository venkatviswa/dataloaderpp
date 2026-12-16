# INT-086 evidence

Synthetic data only (a made-up client, workspace and tables from `scripts/ui_screenshots.py`). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new window tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/prepare-footer-standard-1440x900.png` | Prepare before Replay all: Continue to Map off, with its reason beside it |
| `screenshots/map-footer-standard-1440x900.png` | Map with unsaved changes and two columns to review: Continue to Validate off, with both reasons |
| `screenshots/validate-footer-standard-1440x900.png` | Validate after a run with 7 blocked rows: Continue to Load off, saying to fix or exclude them |

Made at 1440x900 with `scripts/ui_screenshots.py --prepare`, `--map` and `--validate`. Fonts differ per machine, so the pictures are looked at, not compared.
