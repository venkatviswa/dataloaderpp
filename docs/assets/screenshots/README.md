# Screenshots

Pictures of the desktop app for the README and the user docs. They are rendered from made-up data with `scripts/ui_screenshots.py` at 1,440 by 900 in the Standard skin, never from real client data.

- `home.png`: Home, with the open workspace's six steps.
- `import-and-profile.png`: an imported table with the profile of one column.
- `prepare.png`: Prepare, with a recipe's steps and the before and after preview.
- `map.png`: Map, linking columns to Salesforce fields.

To render them again, run for example `uv run python scripts/ui_screenshots.py --out shots --home --skins standard --sizes 1440x900` with `QT_QPA_PLATFORM=offscreen`.
