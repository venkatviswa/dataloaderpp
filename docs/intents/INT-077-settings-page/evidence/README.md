# INT-077 evidence

Pinned to commit 5430774. Synthetic data only (a made-up client and made-up folder paths in the screenshots). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/settings-standard-1280x800.png` | Settings as five cards in two columns: Appearance beside Loading, Workspaces beside This install, then Command line, with Reset preferences in the footer |
| `screenshots/settings-dark-1280x800.png` | The same in the Dark skin |
| `screenshots/settings-glass-1280x800.png` | The same in the Glass skin, the one Venkat used for his hand check |
| `screenshots/settings-standard-900x800.png` | A narrow window: the cards stack in one column |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --settings --out shots`.
