# INT-012 gate run

Code in one commit: d1fd9e5. Cloud workspace, Linux x86_64, CPython 3.14.6, PySide6 6.12.1, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,983 passed, 2 skipped (97 new). mypy strict, ruff, import contracts (7 kept), core branch coverage (99% total) and the secret scan green. Coverage of the new modules: `ui/skins.py` 100%, `ui/theme.py` 100%, `ui/shell.py` 95%, `ui/presenter.py` 93%, `ui/app.py` 91% (the uncovered lines are the real dialogs, the help box and the event loop, which a hand check covers). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. `check_scope`: 14 files changed, 0 out of scope; `scan_secrets`: 0 findings.

GitHub Actions: not run (spending limit since Dec 13; Venkat chose to keep building on local checks). INT-012 is listed in docs/delivery/ci-owed.md. Windows and macOS runs (native platform plugin) are owed with it.

## Done when

- Layout of mockup 01, Privacy greyed and marked V1: `test_title_and_regions_match_mockup_01`, `test_navigation_rail_has_text_labels_and_privacy_is_greyed`, `test_rail_switches_pages`; screenshots of all four skins looked at by hand in the cloud workspace (offscreen).
- Recents per active client; Clear recents, Remember recents, Reset preferences: `test_client_list_switches_the_active_client_and_its_recents`, `test_clear_recents_from_home`, `test_settings_remember_recents_and_clear_all`, `test_reset_preferences_needs_a_confirmation`, and in the presenter `test_open_records_a_recent_for_the_active_client_only`, `test_remember_recents_off_records_nothing`, `test_clear_recents_for_this_client_and_for_all`, `test_reset_preferences_resets_preferences_only`.
- Skin and geometry saved and restored: `test_settings_changes_and_saves_the_skin`, `test_geometry_is_saved_on_close_and_restored`, `test_theme_is_saved_to_preferences_toml`, `test_window_geometry_round_trips`; nothing from data in the file: `test_preferences_file_holds_no_names_or_ids`.
- Contrast: `test_text_meets_the_contrast_minimum` and `test_focus_ring_stands_out_from_every_background` for each skin and the Glass fallback.
- Names and Tab order under each skin: `tests/gui/test_shell_accessibility.py` (Home and Settings pages).
- `dataloaderpp-gui --smoke` exits 0: `test_smoke_opens_and_exits_zero`; a set-aside preferences file is reported: `test_unreadable_preferences_start_with_defaults_and_say_so`.
- Hand check on Venkat's laptops: owed (offscreen only here). Noted in the intent ledger.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The Environment Manager dock shows a client list until INT-013 builds the tree (mockup 02). Quick offline import is shown disabled until the grid (INT-014). Both are stated on screen.
- [Spec] `system` stays the stored default and shows Standard on a light desktop, so older files and the INT-008 tests stay valid; `light` stays a valid value and shows Standard.
- [Bugs] Qt's exclusive button group lets Tab reach only the checked button, so the rail's group is not exclusive and `go()` sets the checked button itself. The Open button stays enabled and says "Select a workspace first." when nothing is selected, because a button enabled mid-Tab was missed by the walk.
- [Bugs] The offscreen screen is 800 px wide, so the restore test compares height only; restoreGeometry clamps width to the screen.
- [Security] The skin and window blobs are the only values written; blobs over the schema's 16 KiB limit are skipped rather than failing the close. Status-bar errors use the services' messages, which name no data.
- [Process] Tests were written first and the red run taken before the code. One test was added after the code (red-run.md says which).

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
