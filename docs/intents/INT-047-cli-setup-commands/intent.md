# INT-047: CLI setup commands

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** CLI-01, CLI-11, CLI-12, CLI-13, ENV-01, ENV-02, ENV-06, ENV-09, ENV-10, STO-09, AC-38
- **ADRs touched:** ADR-0020 (no new codes expected; a refused confirmation uses `cancelled`, 3)
- **Size:** two days part-time, in two commits: (1) `dlpp client` and `dlpp env`; (2) `dlpp workspace` with `assign`, and the AC-38 two-client scan
- **Status:** in progress
- **Mockup:** none

## Why

So nobody needs the desktop app even once to set up clients, environments and workspaces, and so every later test and CI job can build its state from the command line.

## Scope

Part 1:

- `src/dataloaderpp/cli/commands/clients.py`: `dlpp client create NAME`, `list [--all] [--search TEXT]`, `show CLIENT`, `rename CLIENT NAME`, `archive CLIENT [--yes]`. `CLIENT` is an ID or the exact name of an active client.
- `src/dataloaderpp/cli/commands/environments.py`: `dlpp env create CLIENT FAMILY ALIAS --type production|sandbox|developer|scratch [--read-only|--read-write]` (the org family is made on first use), `list CLIENT [--all]` (families and environments with connection state, verified org ID and the production or read-only marking, ENV-06), `show ENV`, `archive ENV [--yes]` and `archive CLIENT FAMILY --family [--yes]`. `ENV` is an environment ID, or `CLIENT FAMILY ALIAS` of an active one.
- Archive asks the user to type the name back in a terminal; with no terminal, or with `--json`, it needs `--yes` and refuses otherwise (exit 3, `cancelled`). Archive never cascades.
- `src/dataloaderpp/cli/main.py`: the command groups join the app; services come from `bootstrap`.

Part 2:

- `src/dataloaderpp/cli/commands/workspaces.py`: `dlpp workspace create NAME (--client CLIENT | --unassigned) [--path PATH] [--delete-on-close]`, `list (--client CLIENT | --unassigned) [--all]`, `show WORKSPACE (--client | --unassigned)`, `archive WORKSPACE (--client | --unassigned) [--yes]`, `assign WORKSPACE --client CLIENT`. `--path` prints the STO-09 warning; `list` shows one scope only.
- `WorkspaceService.assign` and its store and index support: an Unassigned workspace moves to a client (index row, the folder's `state.sqlite` and, for a default location, the folder itself under `clients/<client-uuid>/`). Assigned workspaces never move between clients (ENV-09).
- `tests/security/test_preferences_scan.py`: the AC-38 two-client scan: after a full CLI session for two clients, `preferences.toml` holds no path, client or workspace name, ID, URL, token or record value.

## Out of scope

- Connection state other than "not connected", verified org ID and `dlpp env verify` (CLI-14): with the first sign-in, INT-021 and INT-023. `dlpp login` (CLI-15): INT-021.
- Client policies, mappings and recipes from files: later intents.
- Moving an assigned workspace to another client: not allowed in V1 (ENV-09).

## Constraints

- Commands call the same services the desktop app will (CLI-01); no rule lives in the CLI.
- No output, log line or error shows a token or secret reference; names appear only in the command's own result, never in logs.
- Every command supports `--json` with one document on stdout, and the ADR-0020 exit codes.
- Tests that must not change: all earlier intents' tests. Assertions that may change, and why: `test_cli_main` keeps the not-built line only for a bare `dlpp`; that stays.

## Decisions made before starting

- A client, family, environment or workspace on the command line is its ID or the exact name of an active one, compared like the registry compares names. An ambiguous or unknown name refuses with exit 3.
- `dlpp env create` makes the org family when it does not exist and says so in the result.
- With no session state, every workspace command names its scope with `--client` or `--unassigned`; there is no remembered "active client" in 0.2.0.
- Typed confirmation compares by the registry's name key, so case and extra spaces do not matter.

## Open questions

- None.

## Files that change

- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/commands/*
- src/dataloaderpp/cli/output.py
- src/dataloaderpp/application/workspaces/*
- src/dataloaderpp/core/workspace.py
- src/dataloaderpp/infrastructure/registry/store.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/bootstrap.py
- tests/unit/test_cli_clients.py
- tests/unit/test_cli_environments.py
- tests/unit/test_cli_workspaces.py
- tests/unit/test_workspace_service.py
- tests/unit/test_workspace_store.py
- tests/unit/test_registry_store.py
- tests/security/test_preferences_scan.py

## Departures

- `ENV` on the command line is an ID or the three names `CLIENT FAMILY ALIAS`, because an alias is unique only inside its family. `--family` is a flag on `dlpp env archive` with `CLIENT FAMILY` as the arguments.
- Missing `--yes` with no terminal or with `--json` refuses with `cancelled` and a message that names `--yes`, rather than the plain "Cancelled" line a wrong typed answer gets.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_cli_clients.py | create, list, search, show, rename, archive with typed confirmation or `--yes`, JSON shape, parity with the service | No such command `client` (exit 2) |
| tests/unit/test_cli_environments.py | create with family made on first use, second production refused (3), list marking and connection state, archive | No such command `env` (exit 2) |
| tests/unit/test_cli_workspaces.py | create per scope, `--path` warning, client-scoped list, show, archive, assign | No such command `workspace` (exit 2) |
| tests/unit/test_workspace_service.py | assign moves an Unassigned workspace and its state; assigned ones refuse | No attribute `assign` |
| tests/security/test_preferences_scan.py | two-client CLI session leaves no value in `preferences.toml` | No such command `client` |

## Done when

- [ ] `dlpp client`, `dlpp env` and `dlpp workspace` work in text and JSON over the same services, with parity tests
- [ ] Archive asks for typed confirmation in a terminal, needs `--yes` otherwise, and never cascades
- [ ] A second active production in one org family is refused from the CLI with exit 3
- [ ] `dlpp env list` shows connection state, verified org ID and the production or read-only marking, and never a token or secret reference
- [ ] `dlpp workspace list` is client-scoped, `assign` moves an Unassigned workspace to a client, and `--path` prints the STO-09 warning
- [ ] The AC-38 two-client scan passes
- [ ] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
