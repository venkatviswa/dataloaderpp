# INT-071 evidence

Pinned to commit 469a9e7. Synthetic data only (a made-up client and five made-up contacts). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/jobs-bulk-errors-standard-1280x800.png` | An ended Bulk job picked on the Jobs page: 3 committed, 1 failed and 1 not sent, its error grouped by code and field, and Create retry table enabled |
| `screenshots/jobs-bulk-errors-dark-1280x800.png` | The same in the Dark skin |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --jobs --out shots`. The script's uploads port returns the test suite's synthetic target and upload, as the window's port rebuilds them from the plan and the schema saved on this computer.
