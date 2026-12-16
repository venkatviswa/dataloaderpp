# INT-088 evidence

Synthetic data only (a made-up client, sandbox and file from `scripts/ui_screenshots.py`). The check reads cached metadata, so no request is made and nothing reaches Salesforce.

| File | What it shows |
|---|---|
| `red-run.md` | The new tests failing before the change, and the 900 px finding |
| `gates.md` | The local gate run and what CI still owes |
| `screenshots/plan_load-standard-1440x900.png` | Load with Plan this load open on Validate's clean rows, before the check: the table, the pinned mapping version, the object, the rows sent and left out, the target, the load settings, and Check and plan |
| `screenshots/plan_load-ready-standard-1440x900.png` | After the check: the API, the safeguards, the code typed, and Run insert on NW UAT in the step footer with "Nothing is sent until you type the approval and press Run." |

Made at 1440x900 with `scripts/ui_screenshots.py --plan_load`. The README and `docs/assets/screenshots` pictures were rendered again in the same way (`--home`, `--explorer`, `--prepare`, `--map`, `--validate`, `--plan_load`, `--quick_load`). Fonts differ per machine, so the pictures are looked at, not compared.
