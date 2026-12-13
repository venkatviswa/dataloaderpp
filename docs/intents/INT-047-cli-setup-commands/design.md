# INT-047 design

## Problem

Every later test, CI job and script needs to build clients, environments and workspaces without the desktop app, by calling the same services the app will use (CLI-01). The commands also need a safe archive and a way to give an Unassigned workspace to a client (ENV-09).

## Options considered

| Option | For | Against |
|---|---|---|
| Name records by ID only | Never ambiguous | Unusable by hand; scripts would have to parse JSON for every step |
| ID or exact active name, compared by the registry's name key (chosen) | Readable commands; the same comparison the registry uses for its unique names | An alias is unique only inside its family, so an environment needs three names |
| Remember an "active client" between commands | Shorter commands | State outside `registry.sqlite`, and a stale active client could write in the wrong scope |

## Chosen approach

- Three Typer groups in `cli/commands/`: `client`, `env`, `workspace`. Each opens its services through `bootstrap` with the environment `main` was given (now carried on `CliState`), so tests point every command at a temporary data folder.
- `_shared.py` finds records: an ID (`client_`, `family_`, `env_`, `ws_` plus 32 hex) or the exact name of an active record in its scope. An unknown name refuses with the registry's or workspace's own not-found error, which never quotes the name.
- `ENV` is an environment ID or `CLIENT FAMILY ALIAS`. `dlpp env create` makes the org family when its name is new and says so (`family_created`).
- Archive asks for the name typed back on a terminal, compared by name key. With `--json` or no terminal it needs `--yes`, and otherwise refuses with exit 3 and `cancelled`. Nothing under the archived record changes.
- Every workspace command names its scope with `--client` or `--unassigned`, exactly one. A workspace of another scope refuses like a missing one (`workspace_scope`).
- `WorkspaceService.assign`: only an active Unassigned workspace; the client must be active. A default-location folder moves under `clients/<client-uuid>/workspaces/`; a chosen folder stays. Order: move the folder and record the client in `state.sqlite`, then change the index row; if the index refuses (a name clash in the client), the folder and state go back.

## Interfaces

- `dlpp client create NAME | list [--all] [--search TEXT] | show CLIENT | rename CLIENT NAME | archive CLIENT [--yes]`
- `dlpp env create CLIENT FAMILY ALIAS --type production|sandbox|developer|scratch [--read-only|--read-write] | list CLIENT [--all] | show ENV | archive ENV [--yes] | archive CLIENT FAMILY --family [--yes]`
- `dlpp workspace create NAME (--client C | --unassigned) [--path PATH] [--delete-on-close] | list (--client C | --unassigned) [--all] | show WS (scope) | archive WS (scope) [--yes] | assign WS --client C`
- `CliState.environ: Mapping[str, str]`; `WorkspaceService.get(id, *, active_client) -> Workspace`; `WorkspaceService.assign(id, client_id) -> Workspace`; `WorkspaceIndex.assign_workspace(workspace)`; `WorkspaceStore.reassign(folder, client_id, new_folder | None)`.
- JSON results: `{"client": …}`, `{"clients": […]}`, `{"family", "family_created", "environment"}`, `{"client", "families": [{…, "environments": […]}]}`, `{"workspace", "warnings"}`, `{"workspaces": […]}`. An environment item adds `production`, `read_only`, `connection_state` (`not_connected` until INT-021) and `verified_org_id` (null until INT-023).

## Risks and how the tests cover them

- A name leaking into logs or preferences: the commands log nothing themselves; services log IDs only; `test_preferences_scan.py` runs a two-client session and finds no name, ID or path in `preferences.toml` and no name in any folder or file name.
- Wrong-scope access: `test_cli_workspaces.py` shows another client's workspace by name and by ID and gets a refusal; `assign` of an assigned workspace refuses.
- A half-done assign: `test_assign_rolls_back_on_a_name_clash` forces the index to refuse and checks the folder, state and listing are back as they were.
- Unattended archive: `--json` and no-terminal runs refuse without `--yes`; a wrong typed name cancels.
