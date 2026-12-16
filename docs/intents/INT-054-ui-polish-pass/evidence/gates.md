# INT-054 gate run

Code in one commit: 7debda9. Cloud workspace, Linux x86_64, CPython 3.14.6, PySide6-Essentials 6.12.1 offscreen, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,298 passed, 2 skipped, 5 deselected (36 new). mypy strict, ruff, import contracts (7 kept), core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-054 is listed in docs/delivery/ci-owed.md. Fusion and system fonts differ on Windows and macOS, so the 1,440 px width checks matter there.

No new Python library. Lucide 1.91.0 SVGs (33 files) were taken from the npm registry's `lucide-static` package and checked against its published sha512 before copying; the wheel built with `uv build` holds all 33 with the license.

Hand check owed: Venkat opens the app on his Mac and looks over Home, Data and Prepare in the four skins.

## Done when

- Fit at 1,440 by 900 in all four skins with no clipped button: `tests/gui/test_ui_polish.py`.
- New tokens pass contrast in all four skins and solid Glass: `tests/unit/test_ui_skins.py`.
- Icons bundled, named, licensed and recoloured per state: `tests/gui/test_ui_icons.py`.
- Empty states and clamped cells: `tests/gui/test_ui_components.py`.
- Before and after screenshots: `screenshots/`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Expand all and Collapse all sit on their own row above the tree, not on the dock's top row as in mockup 02 (width); recorded under Departures.
- [Spec] Screenshots are evidence, not baselines: fonts differ by machine, so nothing compares them pixel by pixel.
- [Quality] `attach_empty_state` wraps the view's `setModel` so a model set later is followed; a view that never gets a model shows its empty state from the start.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
