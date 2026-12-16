# INT-089 evidence

Synthetic data only (the made-up client and workspace from `scripts/ui_screenshots.py`). Nothing reaches Salesforce.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/home-standard-1440x900.png` | The header with the B-Midnight icon at 24 px before the DataLoader++ wordmark, Standard skin |
| `screenshots/home-dark-1440x900.png` | The same header on the Dark skin |
| `screenshots/about-standard.png` | About with the icon at 64 px beside the name |

Made with `scripts/ui_screenshots.py --home --skins standard,dark --sizes 1440x900` and a one-off render of the About dialog offscreen. The Dock, Cmd-Tab and taskbar icon can't be pictured offscreen; the tests check that the window icon carries every size. The Windows and Mac packaging run, which builds the EXE with the ICO and version resource and the bundle with the ICNS and names, runs in CI's packaging job after a push.
