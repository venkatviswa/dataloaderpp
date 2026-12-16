# INT-089: App icon and name

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05, CLI-16
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** done
- **Mockup:** none (Venkat's own icon art, set B-Midnight)

## Why

Venkat, Dec 16 (17:16Z): "when I do a command tab between apps this app has a rocket icon with Python as app name. Is that changeable ?" At 17:28Z he picked the B-Midnight set from the three he uploaded: "Sure use midnight and use the different px files as appropriate. Add the fix after the step flow work". At 17:34Z he set the Mac bundle identifier: "Use com.venkatviswa".

## Scope

- Venkat's B-Midnight art ships with the app as package data in `src/dataloaderpp/ui/brand/`: the PNGs from 16 to 512 px and the SVG, unchanged.
- At start, the app is named DataLoader++ and its window icon is built from every PNG size, so Qt picks the right one for the Dock, Cmd-Tab, the taskbar, Alt-Tab and the title bar. On Windows the app sets its own taskbar ID (com.venkatviswa.dataloaderpp), so a run from source groups under the DataLoader++ icon, not Python's.
- The header shows the icon at 24 px before the DataLoader++ wordmark; About shows it at 64 px.
- Packaging: `DLPP.icns` and `DLPP.ico` in `packaging/brand/`. The PyInstaller spec gives the Mac bundle that icon, the identifier com.venkatviswa.dataloaderpp and CFBundleName and CFBundleDisplayName DataLoader++, and gives the Windows EXE the ICO and a version resource with ProductName and FileDescription DataLoader++.

## Out of scope

- The name Cmd-Tab and the Mac menu bar show when the app runs from source: macOS takes it from the Python program, so it stays "Python" until the app runs as a bundle.
- Signing, notarization, the DMG's own volume icon and an installer (INT-046 and later).

## Constraints

- No new library. The art is used as Venkat supplied it; no icon is drawn here.
- The headless CLI keeps no Qt import.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Set B-Midnight (Venkat, 17:28Z). Bundle identifier com.venkatviswa.dataloaderpp (Venkat, 17:34Z).

## Open questions

- None.

## Done when

- [x] The window icon carries every bundled size and the app is named DataLoader++.
- [x] The header and About show the icon at their sizes.
- [x] The spec names the ICNS, ICO, bundle identifier, bundle names and Windows version resource. The packaging run on Windows and macOS that builds with them is owed to CI, after a push he approves (docs/delivery/ci-owed.md).

## Files that change

- CHANGELOG.md
- docs/ARCHITECTURE.md
- docs/FEATURES.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-089-app-icon-and-name/intent.md
- docs/intents/INT-089-app-icon-and-name/evidence/README.md
- docs/intents/INT-089-app-icon-and-name/evidence/red-run.md
- docs/intents/INT-089-app-icon-and-name/evidence/gates.md
- docs/intents/INT-089-app-icon-and-name/evidence/screenshots/home-standard-1440x900.png
- docs/intents/INT-089-app-icon-and-name/evidence/screenshots/home-dark-1440x900.png
- docs/intents/INT-089-app-icon-and-name/evidence/screenshots/about-standard.png
- packaging/brand/DLPP.icns
- packaging/brand/DLPP.ico
- spikes/int002/dataloaderpp.spec
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/brand/DLPP.svg
- src/dataloaderpp/ui/brand/DLPP-16.png
- src/dataloaderpp/ui/brand/DLPP-20.png
- src/dataloaderpp/ui/brand/DLPP-24.png
- src/dataloaderpp/ui/brand/DLPP-32.png
- src/dataloaderpp/ui/brand/DLPP-40.png
- src/dataloaderpp/ui/brand/DLPP-48.png
- src/dataloaderpp/ui/brand/DLPP-64.png
- src/dataloaderpp/ui/brand/DLPP-96.png
- src/dataloaderpp/ui/brand/DLPP-128.png
- src/dataloaderpp/ui/brand/DLPP-256.png
- src/dataloaderpp/ui/brand/DLPP-512.png
- src/dataloaderpp/ui/branding.py
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/ui/help_dialogs.py
- src/dataloaderpp/ui/shell.py
- tests/gui/test_app_icon.py
- tests/unit/test_spike_spec.py

## What changes in each file

- `src/dataloaderpp/ui/brand/` (new): Venkat's B-Midnight PNGs from 16 to 512 px and the SVG, unchanged.
- `src/dataloaderpp/ui/branding.py` (new): `app_icon()`, one icon from every size; `brand_pixmap()`, one size drawn sharp at the screen's pixel ratio; `name_the_app()`, the name DataLoader++, the window icon and, on Windows, the taskbar ID.
- `src/dataloaderpp/ui/app.py`: names the app right after the `QApplication` exists.
- `src/dataloaderpp/ui/shell.py`: the 24 px icon before the wordmark in the header.
- `src/dataloaderpp/ui/help_dialogs.py`: About shows the 64 px icon beside the name.
- `packaging/brand/` (new): the ICNS and ICO from the same set.
- `spikes/int002/dataloaderpp.spec`: the icons, the bundle identifier, CFBundleName and CFBundleDisplayName, the version from `pyproject.toml`, and a Windows version resource for both programs.
- `tests/unit/test_spike_spec.py`: the spec runs against a stand-in for PyInstaller's version-resource module, since tests don't install PyInstaller; two new tests read the Windows version resource and the Mac bundle's names and identifier.
- Docs: Changelog, Features (and its help copy), test plan, architecture and ledger.

## What changed from the plan

- The icon settings went into the packaging spike's spec, the one CI's packaging job builds on Windows and macOS, because the release spec isn't written yet (INT-046 and INT-049). The program and folder names stay DataLoaderPP and dlpp, since the smoke test and the workflow use those paths; the bundle shows DataLoader++.
- The packaging run on Windows and macOS that builds with these settings is owed to CI, as for every intent closed on local checks.
