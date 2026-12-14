# INT-012: Desktop shell

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** §3.2 (workbench shell, accessibility), NFR accessibility, STO-02 and STO-04 (preferences through the INT-008 store), STO-08 (recents shown per active client, Clear recents, Remember recents), ENC-01 and DEC-04 (unencrypted-disk warning shown), GUI-01, GUI-02, GUI-05, GUI-08
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** docs/diagrams/mockups/01-workspace-home.md (mockup 01, approved by Venkat on Dec 14 as drawn)

## Why

Venkat approved mockup 01 on Dec 14 ("Good with mockup 01"). This gives him a desktop window to open: the workbench frame every later screen sits in, the Home page with his recent workspaces for the active client, Settings, and the four skins he asked for on Dec 14 (Standard, Dark, High contrast, and Glass: "Add Glass to MVP too").

## Scope

- `src/dataloaderpp/core/preferences.py`: `Theme` gains `standard`, `high_contrast` and `glass`. `system` stays the default and `light` stays valid, so older files still load; both show as Standard on a light desktop.
- `src/dataloaderpp/ui/skins.py` (new, no Qt) and `src/dataloaderpp/ui/theme.py` (new, applies a skin to Qt): the skin layer.
  - One set of named tokens per skin (window, panel, text, muted text, accent, accent text, border, focus, warning, disabled), turned into a `QPalette` and one stylesheet.
  - Standard (blue on white), Dark, High contrast (black and white with a yellow focus ring), Glass (translucent panels and a soft gradient painted by Qt itself, no backdrop blur, with a solid version of the same colors).
  - `resolve_skin(theme, color_scheme, high_contrast)`: System follows the desktop (high contrast first, then dark, else Standard); `light` is Standard; Glass uses its solid version when the desktop asks for more contrast.
  - Contrast ratios computed from the tokens (WCAG formula); Glass is checked with its panels laid over the darkest and lightest point of its gradient.
- `src/dataloaderpp/ui/presenter.py` (new): `ShellPresenter`, the shell's only link to the services (GUI-01). It lists clients, the active client's recents and workspaces, the Unassigned workspaces, a workspace's details, the breadcrumb text, and it creates, opens and assigns workspaces, saves the skin and window geometry, resets preferences, clears recents and turns Remember recents on or off. Tested without widgets.
- `src/dataloaderpp/ui/shell.py` (new): `MainWindow`, laid out as mockup 01.
  - Header: workspace button, breadcrumb (client, org, environment, "Not connected"), Activity and Help.
  - Left dock "Environment Manager": the client list with Unassigned, which sets the active client. The tree inside it is INT-013.
  - Navigation rail with text labels: Home, Data, Profile, Query, Prepare, Privacy (disabled, labeled "V1"), Map, Validate, Jobs, Quick Load, Advisor, Settings. Pages not built yet say which release brings them.
  - Home page: Open workspace, New workspace, Quick offline import (disabled until the grid, INT-014), the guided-start steps, the Recent table for the active client with Clear recents, and the Unassigned panel with Assign to client.
  - Right context pane: the selected workspace's client, datasets, retention and last opened time, with Open.
  - Status bar: workers idle, Salesforce not connected, the disk-encryption state from the last opened workspace (text, never color alone), and a skin picker.
  - Settings page: skin, Remember recents, Clear recents (this client, all clients), Reset preferences with a confirmation.
  - Window size and layout saved to `preferences.toml` on close and restored on start.
- `src/dataloaderpp/ui/app.py` (new): `main(argv)` builds the services through `bootstrap.py`, loads preferences (showing the set-aside notice if the file was unreadable), applies the skin and opens the window. `--smoke` opens and closes the window and exits 0, for the packaged smoke test later.
- `pyproject.toml`: a `dataloaderpp-gui` entry under `[project.gui-scripts]`. No new library.

## Out of scope

- The environment tree, its filter and context actions: INT-013 (mockup 02).
- The data grid, profile view and Quick offline import: INT-014.
- Screenshot baselines per skin: GUI-06 is P1 for 0.4.0; this intent only renders each skin once to check it draws.
- Font scaling control in Settings: the `appearance.font_scale` setting is applied at start; a control follows with INT-014's grid.
- Packaging the GUI entry point into the bundle: INT-046.
- The OS keyring, connections and anything that talks to Salesforce.

## Constraints

- The UI imports application services, core and `bootstrap.py` only, never infrastructure or connectors (import-linter). The CLI still never imports PySide6.
- No new library. PySide6-Essentials and pytest-qt are already approved.
- Nothing from data goes into `preferences.toml`: only the skin and Base64 window geometry and state (STO-03).
- Recents and workspace names come from `registry.sqlite` and are shown only for the active client (STO-08).
- Status and environment marking never rely on color alone (GUI-05); every interactive widget has an accessible name and Tab reaches every action, under every skin.
- Tests that must not change: all existing tests, including the default `system` theme and `light` staying valid in `test_core_preferences.py`. Assertions that may change: none.

## Decisions made before starting

- Mockup 01 approved as drawn (Venkat, Dec 14): text navigation rail, Privacy greyed and marked V1, the context pane beside the main page, Quick Load confirmed by typing the environment name (that confirmation lands with Quick Load, INT-044).
- Skins: Standard, Dark, High contrast and Glass, all four in the MVP (Venkat, Dec 13 and Dec 14). Glass is an approximation in Qt: translucent panels and gradients painted inside the window, no backdrop blur, and a solid fallback.
- `system` stays the stored default, and on a light desktop it shows Standard, so Standard is what a new user sees. This keeps every saved file and existing test valid.
- The left dock shows the client list until INT-013 replaces it with the tree, so the active client and its recents work now.
- Window geometry and state are saved as Base64 in the existing `window` table; no new preference keys.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/preferences.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/theme.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/__init__.py
- pyproject.toml
- uv.lock
- tests/unit/test_ui_skins.py
- tests/unit/test_ui_presenter.py
- tests/unit/test_core_preferences_skins.py
- tests/gui/test_shell.py
- tests/gui/test_shell_accessibility.py
- tests/gui/test_app.py
- docs/diagrams/mockups/01-workspace-home.md

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_preferences_skins.py | `standard`, `high_contrast`, `glass` load and save; `light` and `system` still load | `Theme` has no such value (validation error) |
| tests/unit/test_ui_skins.py | four skins with every token; System follows high contrast, then dark; `light` is Standard; Glass goes solid under high contrast; text and accent pairs meet 4.5:1 (7:1 for High contrast), Glass over its gradient | `dataloaderpp.ui.skins` missing |
| tests/unit/test_ui_presenter.py | clients and Unassigned; recents only for the active client; create, open (with the disk warning), assign; skin and geometry saved; reset preferences; clear recents; Remember recents | `dataloaderpp.ui.presenter` missing |
| tests/gui/test_shell.py | window parts as mockup 01; Privacy disabled and labeled V1; switching client changes the recents; New workspace adds a row; Open shows the encryption state as text; Settings changes the skin and saves it; geometry saved on close and restored | `dataloaderpp.ui.shell` missing |
| tests/gui/test_shell_accessibility.py | under each of the four skins: every interactive widget named, Tab reaches every enabled action, the window renders | `dataloaderpp.ui.shell` missing |
| tests/gui/test_app.py | `main(["--smoke"])` exits 0 over a throwaway data folder; an unreadable preferences file shows the notice and starts with defaults | `dataloaderpp.ui.app` missing |

## Done when

- [x] The window matches mockup 01's layout, under each of the four skins, with Privacy disabled and marked V1
- [x] Recents show only for the active client; Clear recents, Remember recents and Reset preferences work from Settings
- [x] The chosen skin and the window geometry are saved to `preferences.toml` and restored
- [x] Every text and accent color pair passes 4.5:1 (High contrast 7:1), Glass included
- [x] Every interactive widget has an accessible name and Tab reaches every enabled action, under each skin
- [x] `dataloaderpp-gui --smoke` exits 0
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Owed after close: a hand check by Venkat on his own machine (noted in the ledger).
