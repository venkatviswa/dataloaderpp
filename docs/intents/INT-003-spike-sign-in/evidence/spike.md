# INT-003 spike: sign-in

Part 1 is desk research, Dec 13, 2026, from Salesforce's own pages. Part 2 is Venkat's live run, still to come. The cloud workspace made no Salesforce call.

## Part 1: what the documentation says

### Delegated `sf` CLI sign-in (CON-08)

- **Command.** `sf org auth show-access-token --target-org <alias>` shows an org's current access token. It asks for confirmation first, and `--json` or `--no-prompt` skips the prompt for scripts ([CLI reference](https://developer.salesforce.com/docs/platform/salesforce-cli-reference/guide/cli_reference_org_auth_show-access-token.html); [View Org Authentication Secrets](https://developer.salesforce.com/docs/atlas.en-us.sfdx_dev.meta/sfdx_dev/sfdx_dev_auth_view_secrets.htm), SPEC [S14]).
- **Secrets are hidden elsewhere since May 27, 2026.** The access token, SFDX auth URL and password are redacted from `sf org display`, `sf org list`, the `sf org login *` commands and others, including `--json`. The redacted field points to `sf org auth show-access-token`. `SF_TEMP_SHOW_SECRETS=true` restores the old output only until summer 2026. Sources: the Salesforce CLI announcement as quoted in [forcedotcom/cli issue 3560](https://github.com/forcedotcom/cli/issues/3560), and a [SharinPix write-up](https://sharinpix.com/blog/salesforce-cli-sensitive-data-update-what-developers-need-to-know/), which names CLI 2.136.8 or later for testing. DataLoader++ must never set that variable; the probe removes it.
- **Output contract.** The docs pages give no JSON schema. The announcement says the result holds `accessToken` under `result`, plus a `warnings` array. Instance URL, username and org ID still come from `sf org display --json`, whose non-secret fields are not redacted. Venkat's run confirms both shapes.
- **Version floor.** Proposed: 2.136.8, the first version named with the new commands. To confirm in the live run.
- **What this changes in CON-08.** The command the SPEC names still exists. A session needs two calls, `org display` for identity and `org auth show-access-token` for the token, unless the live run shows the token command also returns the instance URL.

### Browser PKCE (CON-01, CLI-14)

- The script follows the standard authorization-code flow with S256 PKCE: `/services/oauth2/authorize` with `code_challenge` and `state`, a loopback redirect on `127.0.0.1`, then `/services/oauth2/token` with `code_verifier` and no client secret, then `/services/oauth2/revoke`. Whether the External Client App accepts a loopback callback with a fixed port, and how it treats a different port, is for the live run.
- **No browser (CLI-14).** The script prints the sign-in URL whether or not a browser opened. With `--no-browser`, a person can open the URL on the same machine. A machine with no browser at all can't finish a loopback flow, which is what device flow (CON-11) is for.

### Blocked apps (CON-10)

- Since early September 2025, most users are blocked from uninstalled connected apps unless the app is installed or they hold "Approve Uninstalled Connected Apps" or "Use Any API Client" ([Salesforce Admins blog](https://admin.salesforce.com/blog/2025/get-ready-for-changes-to-connected-app-usage-restrictions), SPEC [S15]).
- The blog gives no exact error code. It only says the message depends on whether API Access Control is on and sends the user to their admin. So DataLoader++ cannot match on one documented code yet. The PKCE script reports the `error` and `error_description` from the redirect, and the CLI probe reports `sf`'s error `name` and `message`, so a real refusal can be captured when one happens.

## Part 2: live run

Venkat ran both scripts on Dec 14, 2026, on his work Mac against his own Developer Edition org. The reports below keep key names and results only. His org ID, user ID, username, instance URL and consumer key are left out on purpose, even though the scripts print some of them on his screen.

### Delegated `sf` CLI sign-in (`probe_sf_cli.py`)

After `sf org login web --alias dlpp-dev` succeeded, the probe reported `ok: true` with no errors.

| Measured | Result |
|---|---|
| `sf --version` | 2.160.6 (an update to 2.161.16 was offered) |
| `sf org display --json` keys | `accessToken`, `alias`, `apiVersion`, `clientId`, `connectedStatus`, `id`, `instanceUrl`, `username` |
| Non-secret fields | `apiVersion` 68.0, `clientId` PlatformCLI, `connectedStatus` Connected; no warnings |
| `accessToken` in `org display` | Still listed as a key, but redacted |
| `sf org auth show-access-token --json` keys | `accessToken` only |
| Token | Present, 112 characters, starts with the org ID |
| Token warnings | One: `sf`'s own notice that the command exposes a sensitive access token |

So the documented contract holds: identity comes from `org display`, the token from `org auth show-access-token`, which returns no instance URL. A session needs both calls.

### Browser PKCE (`pkce_loopback.py`)

The round trip passed on the third try (`ok: true`).

| Measured | Result |
|---|---|
| Browser opened | Yes |
| Redirect URI | `http://127.0.0.1:1717/callback`, accepted by the External Client App |
| Callback | Code returned, no `error` |
| Token response keys | `access_token`, `id`, `instance_url`, `issued_at`, `refresh_token`, `scope`, `signature`, `token_type` |
| Scope and type | `refresh_token api`, Bearer |
| Refresh token | Returned, then revoked by the script |

Three findings from the first two tries:

1. **Quoted consumer key.** Unquoted on the command line, the key was cut by the shell and Salesforce answered with an invalid client id. With double quotes it worked. The app will take the key from a field or file, so this matters only for the CLI and for any help text that shows a command.
2. **The browser upgraded the loopback redirect to https.** After he allowed access, the browser opened `https://127.0.0.1:1717/...` and showed "This site can't provide a secure connection", so the script never got the callback and timed out with "no redirect arrived in time". Retyping the address with `http` delivered the callback and the page said the tab could be closed. The app can't rely on every browser leaving a loopback address alone.
3. **Corporate TLS.** Python refused Salesforce's certificate (`CERTIFICATE_VERIFY_FAILED`) because his work network re-signs TLS with a company CA that is in the macOS keychain but not in Python's bundle. He exported the keychain roots and pointed `SSL_CERT_FILE` at them, and the token exchange then worked. The `sf` CLI had no such problem.

### TBCs settled and carried

| Item | Status |
|---|---|
| CON-08 command and output | Settled: two calls, `org display --json` for identity and `org auth show-access-token --json` for the token |
| CON-08 version floor | Settled: keep 2.136.8 as the floor; 2.160.6 observed working. INT-021 rejects older versions with a clear message |
| CON-08 token warning | Carried to INT-021: expect one warning on every token call and don't show it as a failure |
| CON-01 loopback with a fixed port | Settled: the External Client App accepts `http://127.0.0.1:1717/callback`. Another port was not tried; carried to INT-022 |
| CLI-14 and the https upgrade | Carried to INT-022: when no callback arrives, the app explains that the address may need `http`, and offers the paste-the-URL fallback (CLI-14) |
| Corporate CA trust store | Carried to INT-022 and INT-021's HTTP client: use the operating system's trust store. The likely way is the `truststore` package, which needs Venkat's yes before it is added |
| CON-10 refusal text | Still unknown: no refusal happened. Both scripts and INT-021/INT-022 report the `error` and message as they come; capture one when it happens |
| Windows | Not run; the live runs were on macOS only |

## DEC-05 recommendation

The live run supports the SPEC's order: an External Client App per client (created or installed by the client's admin) for PKCE, and delegated `sf` login as the day-one fallback, with JWT for CI only. Both paths worked on a locked-down work Mac; `sf` was the smoother one because it carries its own certificates.

Venkat decided DEC-05 this way on December 14, 2026 ("Sure go ahead with 2 and 3 as per spec suggestion"); SPEC §19.1 records it.
