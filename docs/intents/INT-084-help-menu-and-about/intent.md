# INT-084: Help menu and About

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** about half a day
- **Status:** done (CI run owed)
- **Mockup:** none

## Why

Venkat, Dec 16 (12:47Z): "Do we need a menu bar with Help about with version , key strokes , help documentation etc ? What's the right place to put". A Help menu was proposed to him, with a Mac menu bar and no in-window menu bar on Windows, and he said yes at 12:49Z ("Yes let's do").

## Scope

- The Help button at the top right of the window opens a Help menu: Keyboard shortcuts, User guide, Report a problem and About DataLoader++.
- Keyboard shortcuts (also F1 and Ctrl+/) shows every key the app binds, by screen, plus the two mouse gestures, and says that Ctrl is Cmd on a Mac. A test checks that the sheet and the keys the app binds are the same set.
- User guide opens Getting started, Features, Command line and Security and privacy inside the app, from copies bundled with the package, so it works offline. Links between those pages move to the page; a link to another doc says it's in the docs folder; a web link opens in the browser.
- Report a problem opens the project's GitHub issues page in the browser, only when clicked.
- About shows the version, Python, Qt, the operating system, the Apache 2.0 license and the third-party notices.
- A `NOTICE` file at the repository root lists the libraries, font and icons that ship with the app and their licenses; the app bundles the same file.
- On a Mac, a menu bar with File (New workspace, Import a file, Settings, Quit), Go (Home, the six steps, next and previous step) and the same Help menu. About, Settings and Quit take the places a Mac expects. Windows and Linux get no menu bar.
- Ctrl+Q quits. The window-wide keys from INT-083 are now actions the menu bar shares, so each key has one owner.

## Out of scope

- Check for updates (in the backlog, needs a network rule first).
- The commit hash in About.
- A ? button at the foot of the rail. The header already had a Help button, so the menu went there rather than adding a second one.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call. Nothing in the menu makes a network call on its own.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat said yes on Dec 16 at 12:49Z ("Yes let's do") to the Help menu, a Mac menu bar and no in-window menu bar on Windows.
- The header's existing Help button opens the menu, in place of a new ? on the rail. Its old one-paragraph note was replaced by the user guide.

## Open questions

- None.

## Done when

- [x] The Help button opens the Help menu, and F1 and Ctrl+/ open the key sheet.
- [x] The key sheet lists every key the app binds and no other.
- [x] The user guide opens offline and matches the docs.
- [x] Report a problem opens the issues page only on a click.
- [x] About shows the version, Python, Qt, the operating system, the license and notices for every runtime library.
- [x] A Mac gets the File, Go and Help menu bar; other platforms don't.

## Files that change

- src/dataloaderpp/ui/components.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/help_view.py
- src/dataloaderpp/ui/help_dialogs.py
- src/dataloaderpp/ui/jobs_page.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/help/GETTING_STARTED.md
- src/dataloaderpp/ui/help/FEATURES.md
- src/dataloaderpp/ui/help/CLI_GUIDE.md
- src/dataloaderpp/ui/help/SECURITY_AND_PRIVACY.md
- src/dataloaderpp/ui/help/NOTICE
- NOTICE
- scripts/copy_help_docs.py
- tests/gui/test_help_menu.py
- docs/FEATURES.md
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-084-help-menu-and-about/intent.md
- docs/intents/INT-084-help-menu-and-about/evidence/red-run.md
