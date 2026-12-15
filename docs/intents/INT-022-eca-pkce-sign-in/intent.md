# INT-022: ECA PKCE sign-in

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** CON-01 (authorization code with PKCE through the system browser, a loopback redirect, state, issuer and instance checked, no client secret), CON-03 (the refresh token only in the OS keyring, revoked when it is not kept), CON-04 (the same org and user verification as the `sf` path), CON-05 (newest API version, 60.0 at least), CON-10 (a blocked app gets the admin message), CLI-14 (`dlpp login --method pkce` opens the browser and prints the URL when it can't), AC-36 (PKCE keeps only a refresh-token reference in the keyring; nothing accepts a password)
- **ADRs touched:** none (ADR-0016 already sets PKCE as the second MVP method)
- **Size:** two days part-time, one commit for the code, one for the docs
- **Status:** in progress
- **Mockup:** none

## Why

DEC-05 makes a client's own External Client App the main way in. This intent lets a consultant sign in to that app in the browser, check which org and user the sign-in reached, bind the org to the environment leaf, and come back later with the saved sign-in, without DataLoader++ ever seeing a password or keeping a token anywhere but the keyring.

## Scope

- `src/dataloaderpp/core/connections.py`: `ConsumerKey` (the External Client App's consumer key; letters, digits, `.`, `_` and `-`, 20 to 256 characters; not a secret, since a public PKCE client has none) and `ConnectionProfile.consumer_key`, allowed on a PKCE profile only.
- `src/dataloaderpp/core/bindings.py`: ports `PkceSession` (an `OrgSession` with its current `refresh_token`), `PkceOpener` (`sign_in(login_url, consumer_key, prompt)`, `resume(login_url, consumer_key, refresh_token)`, `revoke(login_url, refresh_token)`) and `BrowserPrompt` (`show(url, opened=…)`, `ask_redirect()`).
- `src/dataloaderpp/core/signin.py`: plain errors for a refused sign-in (Salesforce's `error` code shown when it is a plain word), a redirect that fails the state or address check, no redirect in time (with the https hint from INT-003), a busy loopback port, a profile with no consumer key, and an expired saved browser sign-in. `ConnectedAppBlockedError` gains wording for an External Client App.
- `src/dataloaderpp/connectors/salesforce/auth/pkce.py`:
  - `make_verifier()`, `s256_challenge()`, `authorize_url()`: 96-character verifier, S256 challenge, `state` from `secrets`.
  - `parse_redirect()`: reads the loopback request or a pasted address. Only `127.0.0.1` on the chosen port and `/callback`, `http` or `https` (a browser may upgrade it); `state` compared in constant time; an `error` comes back as a refusal, a blocked app as CON-10.
  - `LoopbackReceiver`: listens on `127.0.0.1` only, answers one `/callback` request with a short plain page and 404 to anything else, and stops.
  - `BrowserFlow`: opens the system browser (or not, with `--no-browser`), shows the URL and the https hint, waits, and offers the paste-the-address fallback when no redirect arrives.
- `src/dataloaderpp/connectors/salesforce/auth/oauth.py`: `OAuthClient` posts to `/services/oauth2/token` and `/services/oauth2/revoke` on the login host only (Salesforce's own domains, https, through the same proxy and OS trust store as `SalesforceHttp`). `TokenGrant` checks the answer: `token_type` Bearer, an access token, an `https` instance on Salesforce's domains, an identity URL on Salesforce's domains whose path is `/id/<00D…>/<005…>`, and a refresh token on the first grant. Salesforce's error JSON becomes a refusal or, for a refresh, an expired sign-in.
- `src/dataloaderpp/connectors/salesforce/auth/identity.py`: `read_identity_for_user()`: the same Organization query as the `sf` path, the org must equal the identity URL's org, and the user must exist and be active in that org.
- `src/dataloaderpp/connectors/salesforce/auth/pkce_session.py`: `PkceTokens` (access token in memory, refreshed with the refresh token on 401, both registered with the redactor), `PkceSession` and `PkceSessionOpener`.
- `src/dataloaderpp/connectors/salesforce/transport.py`: the connection and proxy helpers become public so the OAuth client reuses them.
- `src/dataloaderpp/application/environments/signin.py`: `SignInService.login_pkce()`; `verify()` and `connect()` take PKCE profiles. Sign in and check first, then write. The refresh token goes to the keyring only after every check and the confirmation pass; if anything fails after Salesforce handed one over, it is revoked and nothing is kept. A rotated refresh token replaces the saved one.
- `src/dataloaderpp/infrastructure/registry/`: schema version 6 adds `connection_profiles.consumer_key`.
- `src/dataloaderpp/cli/commands/signin.py`: `dlpp login ENV --method pkce (--consumer-key KEY | --consumer-key-file PATH) [--my-domain HOST] [--port 1717] [--no-browser] [--wait SECONDS] [--name] [--confirm-org]`; `dlpp verify` and the read commands work with a PKCE profile.
- `src/dataloaderpp/bootstrap.py`: the PKCE opener over the OS trust store.

## Out of scope

- The Environment Manager's sign-in screen: INT-023 (mockup 04).
- Revoking on `connection disconnect` and archive, which today only delete the keyring entry: backlog line added.
- Device flow, JWT and client credentials: V1.
- A loopback port other than 1717 was not tried live (INT-003); `--port` exists, and the app's callback URL must match it.

## Constraints

- No live Salesforce call in tests: a fake browser, a fake connection and a real loopback socket on `127.0.0.1` with a free port.
- The access token, refresh token, code and verifier never reach the registry, a workspace, a log line, an error message, a process argument or output. Tests check each.
- The consumer key is never logged or printed; it is stored in the user's own registry only. Venkat's key is in no committed file.
- No client secret anywhere (CON-01).
- No new library: `http.client`, `http.server`, `webbrowser`, `hashlib`, `secrets` from the standard library; `truststore` and `keyring` already approved.
- Core imports only the standard library and Pydantic; connectors never import application.
- Tests that must not change: all existing tests. Tests that pin "PKCE refused" in `verify` and `connect` (INT-021, INT-032) change to the new behavior, and schema version tests read the current version.

## Decisions made before starting

- DEC-05 (Venkat, December 14): an External Client App per client with PKCE is the main sign-in.
- INT-003 live run (December 14): the app accepts `http://127.0.0.1:1717/callback`; the token answer has `access_token`, `id`, `instance_url`, `issued_at`, `refresh_token`, `scope`, `signature`, `token_type`; scope `refresh_token api`. The browser upgraded the loopback to https once, so the app explains the fix and offers to take the pasted address. The key is taken from an option or a file, so shell quoting matters only in help text. TLS uses the OS trust store.
- The user is taken from the identity URL in the token answer, which arrives over TLS from the login host in exchange for this sign-in's code, and is checked against the org's own User row. The identity service itself is not called, because the spike's app had only the `api` and `refresh_token` scopes.
- `--method pkce` replaces the `browser` placeholder, as CLI-14 names it.
- The consumer key lives on the profile, since each client's admin creates its own app (DEC-05).

## Open questions

- [x] Does the identity URL's host have to equal the login host? Not required: it must be on Salesforce's domains, and the org is proven by the Organization query over the session. The live run records what the host was.

## Files that change

- src/dataloaderpp/core/bindings.py
- src/dataloaderpp/core/signin.py
- src/dataloaderpp/core/connections.py
- src/dataloaderpp/connectors/salesforce/auth/__init__.py
- src/dataloaderpp/connectors/salesforce/auth/pkce.py
- src/dataloaderpp/connectors/salesforce/auth/oauth.py
- src/dataloaderpp/connectors/salesforce/auth/pkce_session.py
- src/dataloaderpp/connectors/salesforce/auth/identity.py
- src/dataloaderpp/connectors/salesforce/auth/sf_cli.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/application/environments/__init__.py
- src/dataloaderpp/application/environments/signin.py
- src/dataloaderpp/infrastructure/registry/migrations.py
- src/dataloaderpp/infrastructure/registry/store.py
- src/dataloaderpp/cli/commands/signin.py
- src/dataloaderpp/cli/exit_codes.py
- src/dataloaderpp/bootstrap.py
- tests/unit/_signin_fakes.py
- tests/unit/_pkce_fakes.py
- tests/unit/test_pkce_flow.py
- tests/unit/test_oauth_client.py
- tests/unit/test_pkce_session.py
- tests/unit/test_identity_reader.py
- tests/unit/test_signin_service.py
- tests/unit/test_signin_pkce.py
- tests/unit/test_core_connections.py
- tests/unit/test_registry_profiles.py
- tests/unit/test_registry_bindings.py
- tests/unit/test_cli_signin.py
- tests/unit/test_cli_reads.py
- tests/unit/test_cli_exit_codes.py
- tests/conftest.py
- pyproject.toml
- tests/security/test_pkce_secrets.py
- tests/security/test_no_password_inputs.py

## Departures

- The network guard in tests/conftest.py gains a `loopback` marker (registered in
  pyproject.toml): a marked test may connect to 127.0.0.1 only, so the redirect listener is
  tested for real. Every other address stays blocked.
- `SignInOutcome` also carries the profile's method and name, so `dlpp login` and
  `dlpp verify` report which kind of sign-in ran.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_pkce_flow.py | verifier and S256 challenge; authorize URL; redirect parsing (state, host, port, path, https upgrade, error, blocked app); loopback receiver answers one callback on 127.0.0.1; browser flow shows the URL and hint; paste fallback; busy port | module missing |
| tests/unit/test_oauth_client.py | code and refresh grants posted to the login host with no secret; answer checks (type, hosts, identity path, refresh token); Salesforce errors; revoke; proxy | module missing |
| tests/unit/test_pkce_session.py | tokens refreshed on 401; rotated refresh token kept; identity read for the identity URL's user; org mismatch refused | module missing |
| tests/unit/test_signin_pkce.py | login binds after confirmation and stores the refresh token; every refusal writes nothing and revokes; verify and connect resume from the keyring; expired sign-in; no consumer key | method missing |
| tests/unit/test_cli_signin.py | `--method pkce` with a fake opener; key from file; URL printed with `--no-browser`; no token or key in output | refused as not built |
| tests/security/test_pkce_secrets.py | tokens, code and verifier in no registry row, log line, output or error | module missing |

## Done when

- [x] `dlpp login --method pkce` signs in through the browser with a loopback redirect, verifies the org and user, binds the leaf after a typed confirmation, and keeps only a keyring reference
- [x] The URL is printed when no browser opens; when no redirect arrives, the https hint is shown and a pasted address is accepted
- [x] State, the redirect address, the token answer's hosts and the identity path are checked; any failure writes nothing and revokes the refresh token
- [x] `dlpp verify`, `schema pull`, `budget estimate` and `xref build` run on a PKCE profile from its saved sign-in
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated

Closed on local checks. Owed: the GitHub Actions run on Linux, Windows and macOS once Actions works again (docs/delivery/ci-owed.md), and Venkat's live run of `dlpp login --method pkce` against his Developer Edition org with the client's External Client App.
