# Mockup 04: Connect, verify, switch and rebind (approved)

Drawn Dec 13, 2026 on the mockups canvas (private artifact, screen 04 of 11). Venkat approved it as drawn on Dec 14 with screens 04 to 10 ("Screens look good. Yes show the icons. And make them very elegant"). Built in INT-023.

Size 1280 × 800, Standard skin, synthetic data (Northwind / Sales).

## Regions

- **Rebind needed banner:** "Northwind / Sales / Full Copy now reports a different org ID (refresh). 2 saved plans that target it are blocked until you rebind them", with Review and rebind.
- **Source and target:** each with its type in words (Production · read-only, Sandbox), breadcrumb, verified org ID and ✓ Verified. Switching target clears any approval.
- **Connection states:** Not configured, Disconnected, Connecting, Verified, Expired, Identity mismatch, Unavailable; shape and words carry each state, not color alone.
- **Last verification:** org ID, org type, user and API version, each with what was expected, what was found and the result. Built as one row per check (name and result, then expected and found), since four columns don't fit the context pane.
- **Blocked by org:** the error when an org blocks the app, with "What to send your admin".
- **Connect dialog:** "Connect {breadcrumb}", the declared type and login host, "How do you want to sign in?" with Browser sign-in (recommended), Use my sf CLI sign-in (alias), Certificate (JWT) for automation (V1, not in 0.3.0); "Connecting… waiting for your browser", Cancel, Connect and verify.
- **Status bar:** workers, the verified environments, "Tokens kept in your system keychain".

## Answers to the screen's open questions

- Order of sign-in methods: browser first and recommended, then the sf CLI (approved as drawn; DEC-05).
- Rebind: one review screen that lists every blocked plan (approved as drawn).
- Disconnect versus delete stored sign-in: not drawn; INT-023 builds one Disconnect that removes the saved sign-in.

## Departure

- "Target can't be a production org in 0.4.0" is not a SPEC rule; the window says "Production · read-only" in words and does not refuse (see INT-023 Departures).
- The last verification is one row per check, not a four-column table, so it fits the context pane (see INT-023 Departures).

## Changed by INT-055 (Dec 15)

The environment details show Connect… (or Test connection once a sign-in profile exists) as the one filled button; Disconnect, View org details, Set as source and target, Open query editor, Rename, Edit and Archive sit under More. See the 02 note.
