# INT-021: Delegated `sf` CLI sign-in

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** CON-08 (sign in through an org the user already authorized in the Salesforce CLI; token in memory only; refresh delegated back to the CLI; never read the CLI's own files), CON-04 (verify org ID, user, org type and API version after sign-in; sandbox status from `Organization.IsSandbox`, never from a host name or label), CON-10 (a blocked connected app gets a plain admin message, never a workaround), CLI-14 (`dlpp login --method sf-cli --alias`, `dlpp verify`, first binding needs a typed confirmation), AC-36 (delegated CLI verifies org ID and user against the leaf binding and blocks on mismatch), ENV-12 and CON-07 (a changed org blocks; the binding history is kept)
- **ADRs touched:** none (ADR-009 already says delegated `sf` tokens stay in memory and every method ends in CON-04 verification and leaf binding)
- **Size:** two to three days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none (CLI only; the Environment Manager's connect and verify actions are INT-023, mockup 04)

## Why

A consultant usually already has the client's org authorized in the Salesforce CLI, and an External Client App may take days to arrive. This intent lets DataLoader++ borrow that sign-in from the command line, check which org and user it actually reached, and bind that org to the environment leaf, so a later load can never land in the wrong org.

## Scope

- `src/dataloaderpp/core/bindings.py`:
  - `canonical_org_id()` and `canonical_user_id()`: a 15 or 18 character `00D` or `005` ID turned into its 18 character form, so comparisons never depend on which form Salesforce gave.
  - `VerifiedType` (`production`, `sandbox`, `developer`, `scratch`), worked out from `IsSandbox`, `OrganizationType` and `TrialExpirationDate` only.
  - `OrgIdentity(org_id, user_id, verified_type, organization_type, api_version, instance_url)`: what one live session proved.
  - `EnvironmentBinding(id, environment_id, profile_id, version, org_id, verified_type, auth_method, api_version, instance_url, verified_at)`: one immutable row of a leaf's binding history.
  - `check_identity()`: the pure rules. The verified type must equal the leaf's expected type; an existing binding must name the same org; a profile that has verified once must reach the same user; no other active leaf may already be bound to the org.
  - Ports `OrgSession` (`identity()`), `SessionOpener` (`open_sf_cli(target)`) and `BindingRepository`.
  - Errors: `OrgTypeMismatchError`, `OrgBindingMismatchError`, `ProfileUserMismatchError`, `DuplicateOrgBindingError` (all exit 12, identity mismatch), `BindingNotConfirmedError`, `SignInMethodNotBuiltError`.
- `src/dataloaderpp/connectors/salesforce/auth/sf_cli.py`:
  - `SfCli`: runs `sf` as a subprocess with fixed arguments (`--version`; `org display --target-org <target> --json`; `org auth show-access-token --target-org <target> --json`), no shell, no stdin, a timeout, `SF_TEMP_SHOW_SECRETS` removed and telemetry off. It never reads the CLI's own credential files.
  - Version floor 2.136.8 (INT-003); older versions are refused with the command to update.
  - Errors mapped from `sf`'s JSON error `name` and message: no sign-in for that alias, an expired sign-in, a blocked connected app (CON-10 admin message), a missing `sf`, a timeout and unreadable output. Messages never quote `sf`'s own text, which can hold a username or host.
  - The token's one expected warning (INT-003) is not a failure.
  - `SfCliTokens`: the access token held in memory for the session only, registered with the redactor, fetched again from the CLI when Salesforce answers 401.
  - `SfCliSessionOpener`: `open_sf_cli(target)` gives a session whose `identity()` runs the live checks.
- `src/dataloaderpp/connectors/salesforce/transport.py`: `SalesforceHttp`, the HTTPS client behind the existing `HttpGet`, `HttpSend` and `HttpWrite` ports. Only `https` instance URLs on Salesforce's own domains; paths under `/services/` only; no redirect followed; a bearer header the logs never see; one token refresh on 401; a size cap on replies; the OS trust store through a context the composition root passes in.
- `src/dataloaderpp/connectors/salesforce/auth/identity.py`: `read_identity()`. The newest API version from `/services/data/` (60.0 at least), the org from `SELECT Id, IsSandbox, OrganizationType, TrialExpirationDate FROM Organization`, and the user ID from `SELECT Id FROM User WHERE Username = '…'` with the username from `sf org display` (the way `sf org display user` does it), escaped for SOQL. The org ID from the query must equal the one `sf` reported.
- `src/dataloaderpp/application/environments/signin.py`: `SignInService.login_sf_cli()` and `verify()`. Sign in and check first, then write: the profile and the first binding are written only after every check passes and, for a first binding, after the confirmation callback agrees. A failed check changes nothing. Log events carry DataLoader++ IDs only.
- `src/dataloaderpp/infrastructure/registry/`: schema version 5 adds `environment_bindings` (append-only: no update, no delete; unique version per leaf) and `connection_profiles.verified_user_id`.
- `src/dataloaderpp/cli/commands/signin.py`: `dlpp login ENV --method sf-cli --alias <alias> [--name] [--confirm-org <org ID>]` and `dlpp verify PROFILE|ENV [--confirm-org]`. A first binding shows the org ID and type and asks the user to type the org ID; with no terminal or with `--json`, `--confirm-org` must match instead.
- `src/dataloaderpp/bootstrap.py`: `signin_service()`.

## Out of scope

- Browser PKCE (`--method pkce`): INT-022.
- Rebind after a sandbox refresh, connection states, switching and the Environment Manager's connect and verify actions: INT-023 (mockup 04). Here a changed org blocks with a message that names rebind.
- `dlpp env list` showing the verified org ID, `dlpp env verify` and `schema pull` over a live session: INT-032.
- Resolving a duplicate org binding: INT-023. Here it blocks.
- JWT (CON-09): V1.

## Constraints

- The access token never reaches the registry, a workspace, a log line, a plan, an error message or a process argument (AC-25 wording, AC-36). Tests check each.
- `sf` gets no argument but the fixed ones and the target, which INT-020's `SfTarget` already limits to letters, digits and `._@+-` and never lets start with `-`, so it can't be read as an option or break `.cmd` quoting on Windows.
- No live Salesforce call in tests: `FakeSfCli` stands in for the subprocess, a fake connection for HTTPS.
- Org ID, user ID, username and instance URL appear only in the user's own registry and terminal, never in committed files or logs.
- Core imports only the standard library and Pydantic; connectors never import application; application reaches `sf` and HTTPS only through core ports.
- Tests that must not change: all existing tests. Schema version tests that pin version 4 move to "the current version".

## Decisions made before starting

- DEC-05 (Venkat, December 14): ECA PKCE is the main sign-in and the `sf` CLI the day-one fallback, so this intent builds the fallback first, as the build order says.
- INT-003 live run (Venkat, December 14): identity from `org display --json`, token from `org auth show-access-token --json`; version 2.160.6 worked; floor 2.136.8; one warning on every token call.
- `keyring` and `truststore` (Venkat, December 14, "Add both"): the HTTPS client uses the OS trust store; no other library is added (the standard library's `http.client` carries the requests).
- The verified type must equal the leaf's expected type exactly; SPEC §5.1.1 says a mismatch blocks activation.
- The typed confirmation is the org ID as shown; a terminal prompt, or `--confirm-org` where nobody can answer.

## Open questions

- CON-10 refusal text: no refusal has been captured (INT-003). The match is on words Salesforce documents (uninstalled or blocked connected app, the two permission names); a real refusal should be captured when one happens and the match checked.
- The user lookup by username is how the CLI itself does it; one live `dlpp login` by Venkat confirms it against a real org.

## Files that change

- src/dataloaderpp/core/bindings.py
- src/dataloaderpp/core/signin.py
- src/dataloaderpp/core/connections.py
- src/dataloaderpp/connectors/salesforce/auth/__init__.py
- src/dataloaderpp/connectors/salesforce/auth/sf_cli.py
- src/dataloaderpp/connectors/salesforce/auth/identity.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/application/environments/__init__.py
- src/dataloaderpp/application/environments/connections.py
- src/dataloaderpp/application/environments/signin.py
- src/dataloaderpp/infrastructure/registry/migrations.py
- src/dataloaderpp/infrastructure/registry/store.py
- src/dataloaderpp/cli/commands/signin.py
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/cli/output.py
- src/dataloaderpp/bootstrap.py
- tests/unit/_signin_fakes.py
- tests/unit/test_core_bindings.py
- tests/unit/test_sf_cli.py
- tests/unit/test_salesforce_transport.py
- tests/unit/test_identity_reader.py
- tests/unit/test_signin_service.py
- tests/unit/test_registry_bindings.py
- tests/unit/test_registry_profiles.py
- tests/unit/test_cli_signin.py
- tests/security/test_binding_verification.py

## Departures

- `cli/output.py`: `CliState` carries the run's redactor, so the access token `sf` hands over is registered with the same redactor that guards every log line of the run.
- `tests/unit/test_cli_signin.py`: the wrong `--confirm-org` case read the error code from text output, which never shows codes; it now uses `--json`. The rule it checks did not change.
- `dlpp verify` with an environment that has more than one profile refuses and asks for the profile ID (`no_connection_profile`), rather than picking one.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_core_bindings.py | 15 to 18 character IDs; verified type from the org fields; type, binding, user and duplicate rules | `dataloaderpp.core.bindings` missing |
| tests/unit/test_sf_cli.py | fixed arguments; environment scrubbed; version floor; missing `sf`; timeout; no sign-in, expired and blocked-app errors; warning ignored; unreadable output; token never in arguments or messages | module missing |
| tests/unit/test_salesforce_transport.py | host allowlist; path checks; bearer header; one refresh on 401; redirect not followed; reply size cap; errors without the token | module missing |
| tests/unit/test_identity_reader.py | newest API version, 60.0 at least; org and user queries; username escaped; org ID must match `sf` | module missing |
| tests/unit/test_signin_service.py | login creates the profile and the first binding after confirmation; refused confirmation, type mismatch and duplicate org write nothing; verify reuses the binding; changed org and changed user block; PKCE profile refused | service missing |
| tests/unit/test_registry_bindings.py | schema version 5; bindings append-only; versions unique per leaf; profile `verified_user_id` | version 4, no table |
| tests/unit/test_cli_signin.py | `dlpp login` and `dlpp verify` with a fake opener; typed confirmation; `--confirm-org`; mismatch exit 12; no token in output | commands missing |
| tests/security/test_binding_verification.py | a mismatch of org, user or type blocks before any write; the token is in no registry row, log line, output or process argument | modules missing |

## Done when

- [ ] `dlpp login --method sf-cli --alias <alias>` signs in through `sf` with no display, verifies the org and user, and binds the leaf after a typed confirmation of the org ID and type
- [ ] `dlpp verify` checks a profile again and blocks on a changed org, user or type with exit 12, writing nothing
- [ ] `sf` runs with fixed arguments only; the token stays in memory and is fetched again on 401
- [ ] A blocked connected app, a missing or old `sf`, an expired sign-in and an unknown alias each give a plain message (CON-10 among them) with tests on `FakeSfCli`
- [ ] The HTTPS client keeps to Salesforce hosts, follows no redirect and uses the OS trust store
- [ ] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
