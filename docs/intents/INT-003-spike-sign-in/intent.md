# INT-003: Spike: sign-in

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** CON-01, CON-04, CON-08, CON-10, CLI-14
- **ADRs touched:** ADR-0009 (delegated sign-in) if the `sf` contract changes what it says; none otherwise
- **Size:** one day part-time, plus one live run by Venkat
- **Status:** done
- **Mockup:** none

## Why

The MVP's first sign-in borrows a session from the Salesforce CLI (CON-08), and the second is browser PKCE with an External Client App (CON-01). Before INT-021 and INT-022 build them, pin down how `sf` hands over an org's access token today, how the PKCE loopback round trip behaves, and what a blocked-app refusal looks like (CON-10).

## Scope

- Desk findings from Salesforce's own documentation, in `evidence/spike.md`.
- `spikes/int003/probe_sf_cli.py`: runs `sf --version`, `sf org display --json` and `sf org auth show-access-token --json` for one alias and prints a report that holds key names, the CLI version and non-secret identity fields only. The token itself never appears: only its length and whether it starts with the org ID.
- `spikes/int003/pkce_loopback.py`: one PKCE (S256) sign-in through the system browser to a `127.0.0.1` loopback redirect, the code exchange and a revoke of the refresh token; prints org ID, user ID, instance URL and which keys came back, never a token. A refused sign-in prints the `error` and `error_description` that came back on the redirect.
- Unit tests for both scripts with fake runners and fake transports.

## Out of scope

- The real sign-in services and `dlpp login` (INT-021, INT-022).
- JWT bearer (CON-09), device flow (CON-11) and client credentials (CON-12).
- Any live Salesforce call from the cloud workspace or CI: the two scripts run only on Venkat's machine against his own Developer Edition org.

## Constraints

- No token, refresh token, auth URL or password in any output, file, log or evidence; the scripts drop `SF_TEMP_SHOW_SECRETS` from the environment they pass to `sf`.
- The scripts never read the CLI's own credential files (CON-08).
- Standard library only, so Venkat can run them with `uv run` and no extra packages.
- Tests that must not change: all of INT-001's and INT-002's. Assertions that may change, and why: none.

## Decisions made before starting

- Live runs are Venkat's, on a free Developer Edition org with synthetic data only; the cloud makes no Salesforce call.
- DEC-05 (OAuth registration per client) is Venkat's; the spike raises it with a recommendation.

## Open questions

- [x] Venkat's live run: output of `probe_sf_cli.py` and `pkce_loopback.py` on his machine (pasted report, no secrets). Answered Dec 14, 2026: both passed on his work Mac; results in `evidence/spike.md` Part 2.

## Files that change

- spikes/int003/*
- tests/unit/_spike.py
- tests/unit/test_spike_sf_cli.py
- tests/unit/test_spike_pkce.py

## Departures

- `tests/unit/_spike.py`: the loader takes the spike folder, so INT-003's scripts load the same way as INT-002's.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_spike_sf_cli.py` | The display summary keeps only allowed identity fields; the token summary reports length and org-ID prefix but never the token; a CLI error is reported with its name and message; the version parser and floor check work; the environment passed to `sf` has no `SF_TEMP_SHOW_SECRETS` | Probe missing |
| `tests/unit/test_spike_pkce.py` | The S256 challenge matches the RFC 7636 test vector; the authorize URL carries the challenge, state and loopback redirect; a callback with the wrong state is refused; a callback with `error` is reported; the token summary never holds a token | Script missing |

## Done when

- [x] Desk findings written with sources: the `sf` commands and output contract as documented, the version floor, the May 27, 2026 change and what CON-10 refusals are documented to say
- [x] Both scripts and their tests in place; full gate green on Linux and in the Windows and macOS gate job
- [x] Venkat's live run recorded: `sf` version, JSON keys of both commands, PKCE round trip result
- [x] CON-08 and CLI-14 TBCs settled or carried to INT-021 and INT-022 with what is still unknown; DEC-05 raised with a recommendation

Owed: the Windows and macOS gate job, while GitHub Actions is stopped (see `docs/delivery/ci-owed.md`). The live runs were on macOS only.
