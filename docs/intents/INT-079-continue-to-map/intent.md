# INT-079: Continue to Map from Prepare

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** PREP-01–06, VAL-01, §3.2, GUI-01
- **ADRs touched:** none
- **Size:** about two hours part-time
- **Status:** done (CI run owed)
- **Mockup:** none (one button beside Replay all)
- **Screen:** Prepare: Continue to Map; Map opens with the table picked; pictures in `evidence/screenshots/`

## Why

Venkat's Dec 16 hand check (02:53Z): "there's no continuity from Prepare screen to Map like a button to continue to Map or something?" No page links to another one yet, so after preparing a table he had to find Map in the rail and pick the table again. Venkat, Dec 16 03:05Z: "Yes, add both".

## Scope

- `ui/prepare_view.py`: remembers the table the last Replay all made; `map_table_id()` gives that table, or the table shown when nothing was replayed since it was picked.
- `ui/prepare_page.py`: a Continue to Map button beside Replay all, enabled when there is a table; it emits `continue_to_map(table_id)`.
- `ui/shell.py`: on `continue_to_map` it opens Map and picks that table there; the environment stays the one in the header.
- `ui/mapping_page.py`: `show_table(table_id)` picks a table by ID, refreshing the list first so a table made a moment ago is there.

## Out of scope

- Links between other pages (Map to Validate, Validate to Quick Load).
- Choosing the object for the user.

## Constraints

- No new library. No new icon file. Synthetic data only. No Salesforce call.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat: "Yes, add both" (Dec 16, 03:05Z), with INT-078; built after it.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/prepare_view.py
- src/dataloaderpp/ui/prepare_page.py
- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/shell.py
- tests/unit/test_ui_prepare_view.py
- tests/gui/test_continue_to_map.py
