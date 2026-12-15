# INT-058: Environment Manager redesign

- **Release:** 0.3.0 (visual standard, third slice)
- **SPEC IDs:** ENV-03, ENV-06, ENV-07, ENV-10, GUI-01, GUI-02, GUI-04, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the tree moves to its own page and the details panel is rebuilt
- **Status:** done
- **Mockup:** reviews/2026-12-15-visual-redesign/02-Environment-Manager (the Dec 15 concept, the visual standard over mockups 02 to 04)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). The Environment Manager is next in the BACKLOG's order, after Home (INT-057).

## Scope

- `ui/environments.py` (no Qt): `NodeDetails` gains chips (the declared type, Verified or Not verified, Read-only for a read-only production, Archived), the active sign-in profile card (name, method, state), the actions shown as their own buttons beside the main one (Set as source, Set as target) and a note ("Production is read-only by default." and its variants). The environment's rows follow the concept's order: Verified type, Declared type, Org ID, State, API version, Write access, Environment ID.
- `ui/skins.py`: chip colors per tone (info, success, danger, neutral) that keep 4.5:1 in every skin, a tinted note card, and both in the contrast pairs.
- `ui/environment_dock.py`: the details panel in the concept's layout: the name as a page heading, the breadcrumb with the chips, tabs (Overview, Sign-in profiles, History), the rows, the Active sign-in profile card, the main action with its icon, Set as source and Set as target, a "…" menu for the rest, and the note. History holds the last verification. The tree shows an icon per node kind (client, org family, environment, Unassigned). The dock's hide button goes, since the manager is a page.
- `ui/environments_page.py`: the Environment Manager page: the page mark and title, Add environment (primary; adds to the selected org family, otherwise opens the Add menu), the filter and tree on the left and the details panel on the right.
- `ui/shell.py`: the page replaces the left dock. The header's Environments button opens it and, pressed again, goes back to the page you came from. View org details opens it. The Context pane holds workspace details only and hides on this page, as it does on the Data Explorer. The header's breadcrumb says Connected for an environment verified this session (it always said Not connected), and the status bar's Salesforce line is right from the start.
- `ui/icons`: seven more Lucide icons from the same 1.91.0 tarball, its sha512 checked again: `layers`, `building-2`, `users`, `server`, `shield-check`, `arrow-up`, `arrow-down`.
- `scripts/ui_screenshots.py --environments`: the page over a synthetic estate at 1280x800, 1440x900 and 1920x1080 in all four skins.

## Out of scope

- Domain and Last verified rows: the app keeps neither yet (BACKLOG).
- A History of past tests and sign-ins: History shows the last verification only until something records more (BACKLOG).
- Read-only drawn as a chip inside the tree row: the row keeps its words for now (BACKLOG).
- The other screens in the new look: one intent each after this one.

## Constraints

- No new Python library. Icons come from the bundled Lucide tarball (approved Dec 14, 2026).
- Services and the presenter's rules stay; selecting a node still never changes the source or the target (GUI-04).
- Synthetic data only.
- Tests that must not change: `tests/gui/test_ui_polish.py`, `tests/gui/test_home.py`, `tests/unit/test_ui_presenter.py`.
- Assertions that may change, and why:
  - `tests/gui/test_shell.py`, `tests/gui/test_environment_dock.py`, `tests/gui/test_data_explorer.py`: there is no Environment Manager dock; the manager is a page, its hide button is gone and the header button opens the page.
  - `tests/gui/test_environment_dock.py`, `tests/unit/test_ui_environments.py`: the Writes row is called Write access, as the concept names it.
  - `tests/gui/test_polish_two.py`, `tests/gui/test_connect_dialog.py`: tests that check a widget is visible open the page first; More is a "…" button, with Set as source and Set as target beside the main button; the last verification is under History.
  - `tests/gui/test_jobs_page.py`: none expected.

## Decisions made before starting

- The plan called this "Environment Manager as a drawer". The concept, which Venkat made the visual standard, draws it as a page of its own and Home without the tree, so it becomes a page.
- Nothing is shown that the app does not know: no domain or last verified time is made up.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/environments.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/environments_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/icons/
- scripts/ui_screenshots.py
- tests/unit/test_ui_environments_view.py
- tests/gui/test_environments_page.py
- tests/gui/test_shell.py
- tests/gui/test_environment_dock.py
- tests/gui/test_data_explorer.py
- tests/gui/test_polish_two.py
- tests/gui/test_connect_dialog.py
- tests/unit/test_ui_connect_view.py
- tests/unit/test_ui_environments.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_environments_view.py | chips per environment state, the profile card, secondary actions, the note, row order, client and family details unchanged | fields missing |
| tests/unit/test_ui_connect_view.py | the profile card and the Verified chip after a sign-in, Disconnected after a disconnect | fields missing |
| tests/gui/test_connect_dialog.py | the header says Connected for a verified environment only | always "Not connected" |
| tests/gui/test_environments_page.py | the page's parts, the header button opens it and goes back, View org details opens it, Add environment adds to the selected family, tabs, profile card, chips colored in every skin with 4.5:1, tree icons, the Context pane hides here, no left dock | page missing |

## Done when

- [x] The Environment Manager matches the concept's layout over a synthetic estate
- [x] Screenshots at 1280x800, 1440x900 and 1920x1080 in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
