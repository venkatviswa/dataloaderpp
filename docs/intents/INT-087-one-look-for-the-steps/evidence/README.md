# INT-087 evidence

Synthetic data only (a made-up client, workspace and tables from `scripts/ui_screenshots.py`). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new window tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/import-strip-standard-1440x900.png` | The Import page: the strip with its here mark on Import, the file icon on the rail, the strip and the page mark |
| `screenshots/map-strip-standard-1440x900.png` | The Map page: the strip with Import done, numbers on the steps to come and the here mark on Map |
| `screenshots/home-quick-import-standard-1440x900.png` | Home: quick import wears Import's file icon; the rail's Load button wears the upload icon |

Made at 1440x900 with `scripts/ui_screenshots.py --explorer`, `--map` and `--home`. Fonts differ per machine, so the pictures are looked at, not compared.
