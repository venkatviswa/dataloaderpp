# INT-079 evidence

Pinned to commit 0489591. Synthetic data only (a made-up client, workspace and table from `scripts/ui_screenshots.py`). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/prepare-continue-to-map-standard-1440x900.png` | Prepare after Replay all, with Continue to Map beside it |
| `screenshots/map-from-prepare-standard-1440x900.png` | Map opened by Continue to Map, with the recipe's output table picked |

Made at 1440x900 with a short script that builds the window as `scripts/ui_screenshots.py --prepare` does, adds a trim step, runs Replay all and clicks Continue to Map. No environment was picked in the header, so Map asks for one. Fonts differ per machine, so the pictures are looked at, not compared.
