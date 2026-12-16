# INT-075 evidence

Pinned to commit 5b1c6da. Synthetic data only (made-up clients, workspaces, files and jobs from `scripts/ui_screenshots.py`). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/data-comfortable-standard-1440x900.png` | The Data Explorer with comfortable rows, the default |
| `screenshots/data-compact-standard-1440x900.png` | The same grid with compact rows: 20 rows in view instead of 15 |
| `screenshots/jobs-compact-standard-1440x900.png` | The Jobs list with compact rows |
| `screenshots/settings-compact-standard-1440x900.png` | Grid rows on the Appearance card, set to Compact |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --explorer` (and `--jobs`, `--settings`) at 1440x900; the compact pictures ran the same script with the grid density set to compact. Fonts differ per machine, so the pictures are looked at, not compared.
