# INT-077: Settings page: preferences and install details, laid out across the page

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** STO-02, STO-03, STO-04, §3.2, GUI-01
- **ADRs touched:** none
- **Size:** about a day part-time
- **Status:** done (local checks; CI run owed)
- **Mockup:** none
- **Screen:** the Settings page, redrawn as cards in the Dec 15 visual standard; pictures in `evidence/screenshots/`

## Why

Venkat's Dec 15 hand check: "Setting page looks rather empty", and "aesthetically use the space so that it doesn't look like how it looks now". Settings held a skin picker, one tick box and three buttons in the top left corner of an empty page.

## Scope

- `ui/settings_view.py` (no Qt): what each card says. Where a value came from (STO-04: "Default", "Saved on this computer", or "Set by DLPP_… for this session"), the text size choices, the read-only loading facts (the Bulk line from `core/routing.DEFAULT_THRESHOLD`, the default records per Bulk job from `core/load_settings`, `core/schema.MIN_API_VERSION`), the workspace facts and the install facts (`InstallInfo`: version, data folder, preferences file).
- `ui/presenter.py`: `ShellPresenter.setting(key)` (the resolved value and its source) and `set_setting(key, value)` for the settings the page edits.
- `ui/settings_page.py`: `SettingsPage`, a title row and a two-column grid of cards that drops to one column on a narrow window: Appearance (skin, text size), Workspaces (remember recents, the two clear buttons, how new workspaces keep files), Loading (read-only), Command line (output format), This install (version, data folder and preferences file with Show folder). Reset preferences sits in a footer row. A setting a `DLPP_*` variable sets is shown greyed with that variable's name.
- `ui/shell.py`: Settings is the new page; the existing names (`settingsSkin`, `skinNote`, `rememberRecents`, `clearRecentsHere`, `clearRecentsAll`, `resetPreferences`) stay. `MainWindow(..., install=InstallInfo)`.
- `bootstrap.py` and `ui/app.py`: the composition root passes the data folder and preferences file to the window (the UI never imports infrastructure).
- `scripts/ui_screenshots.py`: Settings scenes.

## Out of scope

- Rows per page and the import defaults (delimiter, encoding, header row). They are in `preferences.toml`, but no screen or command uses them yet, so the page leaves them off rather than offer a control that does nothing.
- Making the Bulk line or new-workspace retention editable: they are not preferences today; that would be Venkat's call.
- Grid density (INT-075) joins the Appearance card when it is built.

## Constraints

- No new library, no new icon file. Synthetic data only. No Salesforce call.
- STO-03: `preferences.toml` never holds a path, name or ID; the folder paths are shown, never saved.
- Tests that must not change: `tests/security/`, the INT-008 preferences tests.

## Decisions made before starting

- Venkat: "Sure let's do it" (Dec 15, 22:01Z) after the card plan was shared.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/settings_view.py
- src/dataloaderpp/ui/settings_page.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/bootstrap.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_settings_view.py
- tests/gui/test_settings_page.py

## Departures

- The card is titled This install rather than About this install, to fit beside Loading.
- A preferences file written by any save holds every value, so after the next start each setting reads "Saved on this computer" even where it equals the default. That is how STO-04 already resolves the file; this intent leaves the store as it is.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_settings_view.py | sources in words; text size choices; loading, workspace and install facts; the presenter saves and resolves a setting, and a variable wins | no `settings_view`; no `setting` or `set_setting` |
| tests/gui/test_settings_page.py | five cards in two columns at 1280 wide and one column when narrow; text size and output format save with their source; a variable greys its control and names itself; Show folder opens the data folder; Reset in the footer | the old form |

## Done when

- [x] Settings shows the preferences the app uses, each with its source, in cards that use the page's width
- [x] Loading facts and install details are shown read-only
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
