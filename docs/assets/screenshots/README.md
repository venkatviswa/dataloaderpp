# Screenshots

Pictures of the desktop app for the README and the user docs. They are rendered from made-up data with `scripts/ui_screenshots.py` at 1,440 by 900 in the Standard skin, never from real client data.

- `home.png`: Home, with the open workspace's six steps.
- `import-and-profile.png`: an imported table with the profile of one column.
- `prepare.png`: Prepare, with a recipe's steps and the before and after preview.
- `map.png`: Map, linking columns to Salesforce fields.
- `validate.png`: Validate, with the checks' results and the rows one check found.
- `load.png`: Load, with Plan this load checked and the approval code typed (`--plan_load`, the `plan_load-ready` picture).
- `quick-load.png`: Quick Load at its approve and run step (`--quick_load`, the `quick_load-ready` picture).
- `query.png`: the SOQL workbench with a read-only query and its results (`--query`).
- `advisor.png`: Load Advisor with the load order, the API plan and the risks (`--advisor`, the `advisor` picture).

Every step page shows the step strip at the top and its Continue button at the bottom right (Run on Load). `import-and-profile.png` is the `--explorer` run's `data` picture, taken on the Profile step.

To render them again, run for example `uv run python scripts/ui_screenshots.py --out shots --home --skins standard --sizes 1440x900` with `QT_QPA_PLATFORM=offscreen`.
