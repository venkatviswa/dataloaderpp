# INT-013: Environment Manager dock (offline)

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** ENV-01, ENV-02, ENV-03, ENV-04, ENV-05, ENV-06, ENV-07, ENV-08, ENV-10, GUI-01, GUI-05
- **ADRs touched:** none
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** docs/diagrams/mockups/02-environment-manager.md (mockup 02, approved by Venkat on Dec 14 as drawn)

## Why

Venkat approved mockup 02 on Dec 14 ("Good with mockups 02 and 03 too"). The left dock in INT-012 lists clients only. This intent replaces it with the Environment Manager from the mockup: the client, org family and environment tree, so he can set up a client's orgs and sandboxes offline before sign-in arrives in 0.3.0.

## Scope

- `src/dataloaderpp/ui/environments.py` (new, no Qt): `EnvironmentPresenter`, the dock's only link to the registry (GUI-01).
  - The tree as plain nodes: clients, their org families ("org · 3 environments") and environments (declared type, production marker as text, connection state as text and a symbol), plus an Unassigned row so offline workspaces stay reachable. Archived nodes only when Show archived is on, marked "archived".
  - The filter rule: a node shows when it, an ancestor or a descendant matches (ancestor-aware, ENV-03); case and spacing ignored, as registry names are compared.
  - The context actions per node (ENV-04): add child, rename and archive on clients and families; on environments only, connect, disconnect, test connection, refresh metadata, view org details, set as source, set as target, open query editor, open a scoped workspace, rename, edit and archive. In 0.2.0 the sign-in actions and the query editor are disabled with "Arrives with sign-in in 0.3.0"; archived nodes have none.
  - The details panel: breadcrumb, declared type ("your label, not proof"), verified type and org ID "Not verified", state "Not configured", API version, writes (production read-only by default), the stable environment ID, and sign-in profiles ("No sign-in profiles yet", ENV-07).
  - Connection states (ENV-06): all seven (not configured, disconnected, connecting, verified, expired, identity mismatch, unavailable) have words and a symbol; offline, every environment is Not configured.
  - Add, rename, edit and archive through `RegistryService`. Adding or editing an environment checks the one-production rule first and says why ("Sales already has a production environment (PROD)…"), ENV-02. Archive asks first and says history is kept (ENV-10).
  - Source and target (ENV-08): picked separately from browsing, each shown as a full client / org / environment breadcrumb with "org ID not verified"; selecting a node only changes the browsing breadcrumb.
  - Expanded nodes saved to and restored from `registry.sqlite` (ENV-03, ENV-05).
- `src/dataloaderpp/ui/environment_dock.py` (new, Qt): the dock body from mockup 02.
  - A custom `QAbstractItemModel` over the presenter's nodes and a `QSortFilterProxyModel` with recursive filtering (ENV-03), in a `QTreeView` with a context menu.
  - Toolbar: + Client, Expand all, Collapse all, hide dock; the filter box; Show archived.
  - Footer: Active, Source and Target breadcrumbs.
  - The details panel, shown in the right context pane when a tree node is selected.
  - The add-environment and edit dialogs with the inline production rule, and the archive confirmation.
- `src/dataloaderpp/ui/shell.py`: the client list is replaced by the dock body; selecting a client or Unassigned sets the active client as before; selecting a family or environment sets the browsing breadcrumb. A header button shows the dock again after it is hidden. The context pane switches between workspace details and node details.
- `src/dataloaderpp/ui/presenter.py`: the breadcrumb takes the org family and environment the tree has selected.
- `src/dataloaderpp/ui/app.py`: builds the `EnvironmentPresenter`.
- `src/dataloaderpp/application/environments/registry.py`: `edit_environment` (name, declared type and writes in one change) and the expanded-node list.
- `src/dataloaderpp/core/registry.py` and `src/dataloaderpp/infrastructure/registry/`: the expanded-node list in a new `tree_state` table (schema version 3), IDs only.

## Out of scope

- Connecting, verifying and sign-in profiles that work: INT-020 to INT-023 (0.3.0, mockup 04).
- Export and import of the registry configuration (ENV-05's last sentence): a later intent; not in mockup 02.
- Sandbox discovery and refresh rebinding (ENV-11, ENV-12): 0.3.0.
- The icon-only rail: still Venkat's question; the rail stays as drawn.

## Constraints

- The UI imports application services and core only, never infrastructure (import-linter); the CLI still never imports PySide6.
- No new library.
- Names stay out of logs and errors (STO-01); `tree_state` keeps IDs only.
- Never color alone (GUI-05): production, archived and connection state are words, with a symbol beside them.
- Tests that must not change: all existing tests. Assertions that may change, and why: `tests/gui/test_shell.py`'s client-list test now picks the client in the tree; the registry schema-version tests see version 3. The shell fixtures stay as they are, because `MainWindow` builds its own `EnvironmentPresenter` when none is passed.

## Decisions made before starting

- Mockup 02 approved as drawn (Venkat, Dec 14). Every leaf shows Not configured in 0.2.0 and Connect is disabled; the drawn mix of states is for 0.3.0.
- DEC-05 (Dec 14): PKCE through an External Client App is the main sign-in and the `sf` CLI the fallback; both land in 0.3.0, so profiles show none yet.
- The Unassigned row sits at the bottom of the tree, so the INT-012 behavior (offline workspaces with no client) stays.
- Source and target are held for the session only; nothing in 0.2.0 uses them yet, and no job or plan can be retargeted by them (ENV-08).

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/environments.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/presenter.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/application/environments/registry.py
- src/dataloaderpp/core/registry.py
- src/dataloaderpp/infrastructure/registry/migrations.py
- src/dataloaderpp/infrastructure/registry/store.py
- tests/unit/test_ui_environments.py
- tests/unit/test_registry_tree_state.py
- tests/unit/test_registry_store.py
- tests/unit/test_registry_service.py
- tests/gui/test_environment_dock.py
- tests/gui/test_shell.py
- tests/gui/test_shell_accessibility.py
- docs/diagrams/mockups/02-environment-manager.md

## Departures

- `src/dataloaderpp/ui/skins.py` changed too: the item-view style named `QListWidget` and `QTableWidget` only, so the tree stayed white under Dark. It now targets `QAbstractItemView`.
- The header's Environments button is its own checkable button, not the dock's toggle action, which Qt disables while the dock can't be closed.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_environments.py | tree nodes with counts and text markers; Unassigned last; archived only with Show archived; ancestor-aware filter; actions per node kind, leaf-only, disabled with reasons offline; details rows; seven connection states as words; one-production message before adding or editing; archive text; source and target breadcrumbs; 25 families render | `dataloaderpp.ui.environments` missing |
| tests/unit/test_registry_tree_state.py | expanded nodes saved and replaced; only client and family IDs accepted; survive reopening; schema version 3 migrates a version 2 file | no `tree_state` table |
| tests/unit/test_registry_service.py | `edit_environment` changes name, type and writes in one change, refuses a second production, refuses an archived environment | method missing |
| tests/gui/test_environment_dock.py | dock parts as mockup 02; filter keeps parents of matches; context menu shows leaf actions only on environments, sign-in actions disabled; add environment shows the production rule and keeps Add disabled; archive asks first; details panel shown; expand state restored; selecting a client switches recents | `dataloaderpp.ui.environment_dock` missing |

## Done when

- [x] The dock matches mockup 02's layout with every environment Not configured and Connect disabled
- [x] Filter keeps the parents of matches; expand and collapse all; the dock hides and comes back; width and expanded nodes restored on restart
- [x] Add, rename, edit and archive clients, families and environments, with the one-production rule shown before saving
- [x] Context actions only where ENV-04 allows them, with a reason on each disabled one
- [x] Production, archived and connection state shown as words, never color alone; every widget named and reachable by Tab under each skin
- [x] Full gate green (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

Owed: the Linux, Windows and macOS gate jobs once GitHub Actions runs again (`docs/delivery/ci-owed.md`), and Venkat's hand check on the real window.
