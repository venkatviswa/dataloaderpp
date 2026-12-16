# INT-078 evidence

Pinned to commit 457fdfd. Synthetic data only (a made-up client, workspace and table from `scripts/ui_screenshots.py`, and a fake org behind the target port). No Salesforce call.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/map-fields-missing-standard-1440x900.png` | Map with Account picked and no fields saved: the target line says Load fields fetches them, read-only, and the fields list says the same |
| `screenshots/map-fields-loaded-standard-1440x900.png` | After Load fields: Account's fields listed, Auto-suggest on, Load fields off, and the result in the status bar |

Made at 1440x900 with a short script that builds Map as `scripts/ui_screenshots.py --map` does, with the fake org from `tests/unit/test_mapping_view.py` in place of a cached schema, and clicks Load fields. Fonts differ per machine, so the pictures are looked at, not compared.
