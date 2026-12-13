# INT-003 sign-in spike

Throwaway proof, not product code. Both scripts run on your own machine against your own Developer Edition org with synthetic data. They print no token, refresh token, auth URL or password: paste their output back as it is.

## 1. Salesforce CLI probe (CON-08)

Needs the Salesforce CLI (`sf`) 2.136.8 or later, and your org signed in to it once (`sf org login web --alias dlpp-dev`).

```bash
uv run python spikes/int003/probe_sf_cli.py --target-org dlpp-dev --out sf-probe.json
```

## 2. Browser PKCE with an External Client App (CON-01)

Needs an External Client App in the same org with OAuth on, callback URL exactly `http://127.0.0.1:1717/callback`, PKCE required, no client secret required for this flow, and the `api` and `refresh_token` scopes. Use its consumer key:

```bash
uv run python spikes/int003/pkce_loopback.py --client-id <consumer key> --out pkce.json
```

Add `--no-browser` to see what happens when no browser can be opened (CLI-14). The script revokes the refresh token at the end.
