# INT-013 design

## Problem

Mockup 02 turns the left dock from a client list into the Environment Manager: a client → org family → environment tree with a filter, context actions, a details panel and source and target picks. All of it has to work offline in 0.2.0, ahead of sign-in in 0.3.0, keep every rule out of the widgets (GUI-01) and never rely on color alone (GUI-05).

## Options considered

| Option | For | Against |
|---|---|---|
| `QStandardItemModel` filled from the registry | Least code | Rules leak into item setup; harder to keep IDs and roles consistent |
| A Qt-free presenter that returns plain nodes, plus a small custom `QAbstractItemModel` | Rules tested without Qt; the model only mirrors nodes; checked by the model tester | Two classes instead of one |
| Filtering in the presenter only | One place for the rule | The view loses its expanded state on every key press |
| `QSortFilterProxyModel` with recursive filtering and auto-accepted children | Qt keeps parents of matches and the subtree of a match; expansion survives | Needs Qt 6 (we have 6.12) |

## Chosen approach

- **Presenter.** `ui/environments.py` has no Qt. `EnvironmentPresenter` builds `EnvNode` trees (clients sorted, Unassigned last), action lists with a reason on each disabled action, details rows, archive wording, the one-production message and the source and target breadcrumbs. An archived client or family shows its children as archived too; the registry itself still never cascades.
- **Model and filter.** `EnvironmentTreeModel` mirrors the nodes (display text = label, detail, marker and state; accessible text = the node's spoken text). `EnvironmentFilter` uses recursive filtering plus `autoAcceptChildRows`, matching names the way the registry compares them (`name_key`). Both pass `qtmodeltester`.
- **Dock.** `EnvironmentDock` holds the toolbar, filter, Show archived, tree and footer. Expanding or collapsing a client or family saves the set at once; while the filter has text, everything is expanded and nothing is saved. The dialogs (`ask_name`, `ask_environment`, `confirm`) are methods so tests replace them.
- **Shell.** `MainWindow(presenter, environments=None)` hosts the dock, a checkable Environments button in the header that follows the dock's visibility (the dock's own toggle action is disabled while the dock is not closable), and a context pane stack: workspace details or node details. Selecting a node sets the active client and the browsing breadcrumb only (ENV-08).
- **Storage.** `tree_state` (schema version 3) holds expanded client and family IDs only, replaced in one transaction.
- **Skins.** The item-view style now targets `QAbstractItemView`, so the tree gets the skin's colors (it was white under Dark).

## Interfaces

- `core.registry`: `TreeNodeId`, `TreeState`; `RegistryStore.expanded_nodes()`, `set_expanded_nodes(ids)`.
- `RegistryService.edit_environment(environment_id, *, alias, expected_type, access_policy)`, `expanded_nodes()`, `set_expanded_nodes(ids)`.
- `ui.environments`: `NodeKind`, `ConnectionState`, `state_text`, `type_text`, `EnvNode`, `filter_nodes`, `ActionState`, `NodeDetails`, `EnvironmentPresenter`.
- `ui.environment_dock`: `EnvironmentTreeModel`, `EnvironmentFilter`, `EnvironmentDock` (signals `nodeSelected(str, object)`, `changed`, `hideRequested`, `message(str)`; `reload`, `select`, `build_menu`, `run_action`, `expand_all`, `collapse_all`), `EnvironmentDialog`, `EnvironmentDetails`.
- `ui.presenter.ShellPresenter`: `registry`, `set_location(family, environment)`.
- `ui.shell.MainWindow(presenter, environments=None)`.

## Risks and how the tests cover them

- A second production environment slips in: `test_add_environment_dialog_shows_the_production_rule` and the `edit_environment` service tests.
- Filter hides the path to a match: `test_filter_keeps_parents_of_matches` and the presenter filter tests.
- An action offered where ENV-04 doesn't allow it: `test_menu_shows_leaf_actions_only_on_environments` and the presenter action tests.
- Selection changes a job or workspace: `test_selecting_a_client_switches_the_recents` (recents follow the client; nothing else changes).
- Names leak into storage: `tree_state` accepts client and family IDs only (`test_registry_tree_state.py`).
- Broken model: `test_tree_model_and_filter_pass_the_model_tester`.
- Keyboard and screen readers: the INT-012 accessibility tests run over the new dock under each skin.
