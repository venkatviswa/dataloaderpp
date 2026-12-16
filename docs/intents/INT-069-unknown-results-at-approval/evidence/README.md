# INT-069 evidence

Pinned to commit 0b1b7ff. Synthetic data only (the Quick Load test workbench's two made-up Account rows, with one row's result set to unknown as a lookup the check could not settle would leave it). No live Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/quick_load-unknown-standard-1280x800.png` | The Check step with one unknown row: the card, the tick box, and Continue off until it is ticked |
| `screenshots/quick_load-unknown-dark-1280x800.png` | The same in the Dark skin |
| `screenshots/quick_load-unknown-accepted-standard-1280x800.png` | Approval after the confirm: "1 unknown result accepted" and the unknown row under Warnings to review |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --quick_load --out shots`.
