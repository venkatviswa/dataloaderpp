# INT-056 evidence

Pinned to commit 555eba0, the INT-056 feature commit. Synthetic data only: 5,000 made-up accounts (fictional 555-01xx phone numbers, example.com addresses), generated with a fixed seed by `scripts/ui_screenshots.py`; no real org, client or record.

| File | What it shows |
|---|---|
| `red-run.md` | The failing test run before the change |
| `gates.md` | `scripts/check.sh` at the commit, gate by gate |
| `screenshots/data-<skin>-<width>x<height>.png` | The Data Explorer, profiled, with Phone selected: page mark, title and size line, Open in Prepare, the toolbar, the grid with type icons and quality bars and the Phone column underlined and tinted, and the inspector (figures, quality bar, formats as bars, data quality, actions), at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass (12 pictures) |

Fonts differ per machine, so the pictures are for looking at, not comparing. They were rendered offscreen on Linux with the bundled Inter.
