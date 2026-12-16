# INT-013 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, PySide6 6.12.1 offscreen, Dec 14, 2026, on the tree committed as 44e123b. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 3,115 passed, 2 skipped. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy). mypy strict and the seven import contracts pass.

GitHub Actions is stopped, so the Linux, Windows and macOS gate jobs are owed (`docs/delivery/ci-owed.md`). A hand check on the real window is Venkat's.

## Done-when checks

- Layout as mockup 02, every environment Not configured, Connect disabled: `test_dock_parts_match_mockup_02`, `test_menu_shows_leaf_actions_only_on_environments`, screenshots.
- Filter, expand and collapse all, hide and show, expanded nodes restored: `test_filter_keeps_parents_of_matches`, `test_expand_and_collapse_all_and_the_state_is_restored`, `test_dock_hides_and_the_header_button_brings_it_back`. Dock width is restored by the INT-012 window state.
- Add, rename, edit, archive with the production rule: `test_add_client_and_family_from_the_dock`, `test_add_environment_dialog_shows_the_production_rule`, `test_add_environment_from_the_menu_adds_a_leaf`, `test_archive_asks_first`, the presenter and `edit_environment` service tests.
- Actions only where ENV-04 allows, reasons on disabled ones: presenter action tests and the menu test.
- Words, not color; named and Tab-reachable under each skin: `test_shell_accessibility.py` over the new dock for all four skins.

## Review (docs/REVIEW.md, three passes)

One Important finding, fixed before commit:

- [Bugs] Under Dark and High contrast the tree kept a white background with light text, because the skin's item-view style named only list and table widgets. The style now targets every item view; the screenshots show all four skins readable.

Nits:

- [Security] `tree_state` accepts client and family IDs only (a CHECK constraint and a Pydantic pattern); no names reach the registry file, logs or errors.
- [Spec] Source and target live for the session only and change nothing else (ENV-08); export and import of the registry (ENV-05's last sentence) is left to a later intent.
- [Bugs] Archiving a family or client shows its children as archived in the tree without archiving their rows, matching the registry's "archive never cascades" rule.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
