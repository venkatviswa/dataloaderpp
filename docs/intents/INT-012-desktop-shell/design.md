# INT-012 design

## Problem

The first screen needs a frame every later screen sits in (§3.2), four skins Venkat asked for (Standard, Dark, High contrast, Glass), and a way to test it without a display or a network (GUI-01, GUI-02). The services, the preferences store and recents already exist (INT-006 to INT-008, INT-047); the shell has to show them, never re-implement them.

## Options considered

| Option | For | Against |
|---|---|---|
| Widgets call the services directly | Less code | Rules end up in widgets; every test needs a display (breaks GUI-01) |
| A presenter with no Qt, widgets only show it | Rules tested without Qt, in the headless job too | One more class |
| Qt style plugins or QML for the skins | Closer to native glass | New dependency or a second UI stack; blur is unreliable on Windows and macOS |
| Tokens, a palette and one stylesheet per skin | No new library; contrast checkable as data | Glass is an approximation |

## Chosen approach

- **Presenter.** `ShellPresenter` takes the registry, workspace and preferences services through small ports. It owns the active client, the open workspace and the disk-encryption state, and returns plain rows. The window calls it and refreshes; nothing else.
- **Skins.** `ui/skins.py` holds each skin as named tokens and builds the stylesheet. It has no Qt import, so the contrast checks run anywhere. Every text color is checked against every background it can sit on. Glass panels are white at 65% over a blue-grey gradient; the check uses the panel blended over both gradient ends. The focus ring needs 3:1 on every background.
- **Applying.** `ui/theme.py` sets the palette and stylesheet on the window, not the application, so tests and dialogs don't leak a skin. System reads the desktop's color scheme and Qt 6.10's contrast preference.
- **Theme values.** `standard`, `high_contrast` and `glass` were added to `Theme`. `system` stays the default (Standard on a light desktop) and `light` stays valid, so no saved file or test breaks.
- **Dock.** The Environment Manager dock lists clients with Unassigned until INT-013 replaces it with the tree; picking one sets the active client for recents.
- **Window state.** `saveGeometry` and `saveState` go to the `[window]` table of `preferences.toml` as Base64 on close and are restored on start; a blob over the schema's limit is skipped.
- **Entry point.** `dataloaderpp-gui` under `[project.gui-scripts]`, so Windows gets no console window. `--smoke` is for the packaged smoke test.

## Interfaces

- `ui.skins`: `SkinId`, `Tokens`, `Skin`, `SKINS`, `GLASS_SOLID`, `PICKER`, `picker_theme`, `resolve_skin(theme, dark=, high_contrast=)`, `contrast_ratio`, `blend`, `backgrounds`, `text_pairs`, `minimum_ratio`, `stylesheet`.
- `ui.theme`: `desktop_preferences()`, `palette(skin)`, `apply_to(widget, skin)`.
- `ui.presenter.ShellPresenter`: `clients`, `select_client`, `active_label`, `breadcrumb`, `recents`, `unassigned`, `details`, `create_workspace`, `open_workspace`, `assign`, `shutdown`, `remember_recents`, `set_remember_recents`, `clear_recents`, `clear_all_recents`, `theme`, `set_theme`, `window_state`, `save_window`, `reset_preferences`; `disk_text(DiskState)`.
- `ui.shell.MainWindow(presenter)`: `refresh`, `go(key)`, `current_page`, `apply_skin`, `skin`; `ask_name`, `ask_client` and `confirm` are the dialogs, replaced in tests.
- `ui.app.main(argv)`: `--smoke`, `--version`.

## Risks and how the tests cover them

- A skin fails contrast: `test_text_meets_the_contrast_minimum` and `test_focus_ring_stands_out_from_every_background`, for each skin and the Glass fallback.
- Glass unreadable where the gradient is darkest: `test_glass_text_is_checked_over_both_ends_of_its_gradient`.
- Another client's recents or workspace shown: `test_open_records_a_recent_for_the_active_client_only`, `test_another_clients_workspace_is_refused`, `test_client_list_switches_the_active_client_and_its_recents`.
- Data leaks into `preferences.toml`: `test_preferences_file_holds_no_names_or_ids`.
- Keyboard users can't reach an action under some skin: `test_tab_reaches_every_action` and `test_every_widget_is_named` for each skin.
- Reset wipes more than preferences: `test_reset_preferences_resets_preferences_only`.
