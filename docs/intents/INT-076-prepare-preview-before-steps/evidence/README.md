# INT-076 evidence

Pinned to commit 812abac. Synthetic data only (the Prepare screenshot table of 246 made-up accounts, whose names have a space at each end, and the test tables). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/prepare-nosteps-standard-1280x800.png` | A table open with no steps: the preview lists its rows, Changed only is greyed out |
| `screenshots/prepare-trim-standard-1280x800.png` | Trim spaces on Name: "·Account 1·" before, "▲ Account 1" after, with the key under the counts |
| `screenshots/prepare-trim-glass-1280x800.png` | The same in the Glass skin, the one Venkat used for his hand check |

Made with `QT_QPA_PLATFORM=offscreen uv run python scripts/ui_screenshots.py --prepare --out shots`.
