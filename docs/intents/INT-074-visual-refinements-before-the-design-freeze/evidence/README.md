# INT-074 evidence

Pinned to commit 8ba8e86. Synthetic data only (made-up clients, workspaces, files and jobs from `scripts/ui_screenshots.py`). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/before-quick_load-ready-standard-1440x900.png` | Approve and run before: one stacked column |
| `screenshots/quick_load-ready-standard-1440x900.png`, `quick_load-ready-dark-1440x900.png` | Approve and run after: the execution sentence and two columns |
| `screenshots/jobs-standard-1440x900.png`, `validate-standard-1440x900.png` | The 28 px page title and tile counts |
| `screenshots/advisor-standard-1440x900.png` | Load Advisor's notes at 13 px |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --quick_load` (and `--jobs`, `--validate`, `--advisor`) at 1440x900. Fonts differ per machine, so the pictures are looked at, not compared.
