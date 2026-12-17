# INT-115: A client picker on Home, in step with the Environment Manager, that the app starts on

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** GUI-01, ENV-08, STO-05
- **ADRs touched:** none (ADR-017 followed: the pick is an ID, so it lives in `registry.sqlite`)
- **Size:** two hours
- **Status:** in progress
- **Mockup:** none (a hand-test fix in the Dec 17 look)

## Why

Venkat's hand test, Dec 17: "So where's the step to choose client ? It's always demo", then "Add the picker". Home named the active client but could not change it; only the Environment Manager tree could, and the app always started on the first client by name.

## Scope

- `ui/shell.py`: Home's header has a Client picker listing each active client and Unassigned, with Add client… at the end. Picking a client selects it in the Environment Manager tree, which sets the active client (ENV-08), so Home's workspace list, the breadcrumb and the tree all follow. Picking in the tree moves the picker. A cancelled Add client leaves the pick as it was. With no client yet, the header keeps its Add client button and the picker is hidden.
- `infrastructure/registry`: schema version 7 adds `app_settings.last_client` (a client ID, '' for Unassigned, NULL for none yet).
- `application/environments`: `RegistryService.last_client_key` and `remember_client` (an unknown client is refused).
- `ui/presenter.py`: `select_client` remembers the pick; `start_client` gives the client picked last while it is still active, else the first by name.
- `ui/app.py`: the app starts on `start_client()`.

## Out of scope

- Archived clients in the picker (the tree's Show archived still shows them).

## Constraints

- No new library. Tests that must not change: `tests/security/`. No ID in `preferences.toml` (ADR-017).

## Decisions made before starting

- The pick is kept even with recents turned off: it is an ID, like the tree's expanded nodes.

## Open questions

- None.

## Departures

- `tests/unit/test_registry_bindings.py` pinned the schema version at 6; it now checks at least 6.

## Files that change

- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/core/registry.py
- src/dataloaderpp/application/environments/registry.py
- src/dataloaderpp/infrastructure/registry/migrations.py
- src/dataloaderpp/infrastructure/registry/store.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_last_client.py | Schema version 7 has `app_settings.last_client` | version 6, no column |
| tests/unit/test_last_client.py | Nothing remembered at first; a pick survives reopening; Unassigned is '' | no `last_client_key` |
| tests/unit/test_last_client.py | An unknown client is refused; the store takes only a client ID | as above |
| tests/unit/test_last_client.py | A version 6 file upgrades and keeps its settings | (guard) |
| tests/gui/test_start_client.py | Start on the first client, the one picked last, Unassigned, or the first when the last is archived | no `start_client` |
| tests/gui/test_home_client_picker.py | Home has a Client picker with each active client, Unassigned and Add client… | no picker |
| tests/gui/test_home_client_picker.py | Picking switches Home's list and the tree; the tree moves the picker | as above |
| tests/gui/test_home_client_picker.py | A pick is remembered; Add client from the picker adds and picks it; a cancelled add keeps the pick | as above |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
