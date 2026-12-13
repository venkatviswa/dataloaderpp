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

Waiting on Venkat: `spikes/int003/README.md` has the two commands.

## DEC-05 recommendation

Keep the SPEC's order: an External Client App per client (created or installed by the client's admin) for PKCE, and delegated `sf` login as the day-one fallback, with JWT for CI only. Final after the live run.
