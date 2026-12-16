# INT-085: Pick a CSV's encoding in the app

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** EXP-01, GUI-01
- **ADRs touched:** none
- **Size:** about two hours
- **Status:** done (CI run owed)
- **Mockup:** none

## Why

Venkat, Dec 16 (14:25Z), on the cp1252 test-data file that only `dlpp import --encoding cp1252` could import: "Add the picker". The app read every CSV as UTF-8 and refused the file, so his hand test needed the CLI for it.

## Scope

- When a CSV isn't UTF-8, the import asks which encoding it was saved in. The picker offers the four encodings `dlpp import --encoding` reads, in the same order: UTF-8, UTF-16, Windows (cp1252) and Latin-1 (ISO-8859-1). It opens on Windows (cp1252).
- The picker names the file, says why it is asking, and shows the first six lines as the picked encoding reads them, redrawn when the pick changes. It reads at most 16 KB for the preview.
- Import tries again with the pick, through the same checks as the CLI. A wrong pick shows the reason in the status bar and asks again. Cancel imports nothing and says so.
- A CSV that isn't UTF-8 is refused before a workspace is made, so a refused or cancelled import leaves no workspace behind.
- A UTF-8 file imports in one step as before. The menu item, Ctrl+I and a dropped file all go through the same path.

## Out of scope

- An encoding choice for XLSX or Parquet, which carry their own.
- A default encoding in Settings, and guessing the encoding.
- Asking up front for every CSV. The app has no import options window; quick import is a file chooser or a drop, so the picker appears only when the file needs it.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat said "Add the picker" on Dec 16 at 14:25Z, after being asked whether to add an encoding picker or use the CLI for that file.
- The picker offers only the encodings the CLI already reads.

## Open questions

- None.

## Done when

- [x] A CSV that isn't UTF-8 opens the picker, and the picked encoding imports it.
- [x] A UTF-8 file never opens the picker.
- [x] Cancel and a refused pick leave no workspace.
- [x] The picker's choices are the CLI's encodings.

## Files that change

- src/dataloaderpp/ui/encoding_view.py
- src/dataloaderpp/ui/encoding_dialog.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/help/FEATURES.md
- tests/gui/test_encoding_picker.py
- docs/FEATURES.md
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/intents/INT-085-encoding-picker/intent.md
- docs/intents/INT-085-encoding-picker/evidence/red-run.md
