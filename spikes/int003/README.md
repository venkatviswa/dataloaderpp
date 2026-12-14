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

## Findings so far (Venkat's work Mac, December 14, 2026; full report still to come)

Browser PKCE run, Python 3.14 framework build, probably behind a corporate proxy that inspects TLS:

1. **Consumer key quoting:** the org answered "invalid client id" until the key was passed in double quotes on the command line. The app takes the key from a form field, so this is a shell quoting note for the spike, not a product change.
2. **Loopback upgraded to HTTPS:** after Allow, the browser sent the redirect to `https://127.0.0.1:1717/callback` and showed "can't provide a secure connection". Typing `http` back delivered the callback (`got_code` true, no error). The app must handle browsers that force HTTPS on loopback: say what to do on the waiting screen and offer the paste-the-URL fallback from CLI-14.
3. **Token exchange refused the certificate:** `URLError: CERTIFICATE_VERIFY_FAILED, unable to get local issuer certificate`. Python's `urllib` uses its own trust store, not the macOS keychain or the Windows certificate store, so a corporate root CA is not trusted. The app should verify against the system trust store (for example the `truststore` library, which would need Venkat's yes as a new dependency). Venkat is retrying with `SSL_CERT_FILE` pointed at an export of the keychain roots.
