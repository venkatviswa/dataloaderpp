# INT-061: Connections redesign

- **Release:** 0.3.0 (visual standard, sixth slice)
- **SPEC IDs:** §9.2, ENV-06, ENV-11, ENV-12, CON-10, CON-13, GUI-01, GUI-04, GUI-05
- **ADRs touched:** none
- **Size:** about half a day; the Connect and Rebind dialogs are re-laid, the sign-in logic stays
- **Status:** done
- **Mockup:** mockup 04 (approved Dec 14) in the Dec 15 visual standard, with the outside review's Connections notes (relayed Dec 15, 04:51Z)

## Why

Venkat accepted the Data Explorer in the new look on Dec 15, 2026 ("This new data explorer rocks. Let's do the next ones"). Connections is next in the BACKLOG's order, after Home (INT-057), the Environment Manager (INT-058), Prepare (INT-059) and the SOQL workbench (INT-060). The review he shared scores the Connections mockup 6.5/10 because it shows the connection dialog, the rebind warning, the verification results and an admin error at once. It asks for separate states: a centered sign-in dialog with the browser and the Salesforce CLI as options to pick, verification results shown step by step, the rebind warning only when it applies, an expandable technical details section, and a calm connected state. It keeps `ConnectionController`, the sign-in logic and the verification services, and redesigns `ConnectDialog` and `RebindDialog`.

## Scope

- `ui/connect_view.py` (no Qt): the sign-in steps for each method (browser: open the sign-in page, sign in, confirm the org, verify; sf CLI: read the sign-in, confirm the org, verify), a step track that moves as the sign-in reports (started, browser opened, org reached, org confirmed, failed, finished), and the technical details of a failure (method, callback address and scopes for the browser, the connection state and the kind of error, never a token, key, username or address).
- `ui/connect_dialog.py`, `ConnectDialog` in three states, one at a time:
  - **Choose:** a header (mark, title, the declared type and login host), the methods as cards to pick (the radio, its hint, and its own fields shown only on the picked card; the certificate card greyed with a V1 chip), Cancel and Connect and verify.
  - **Verifying:** the steps with their marks (waiting, in progress, done, stopped), the progress line, and the org confirmation inside the dialog when a first binding asks for it.
  - **Stopped:** the steps up to where it stopped, the result on a warning card, "What to send your admin" when an org blocks the app, a Technical details section that opens and closes, and Back to the sign-in options or Try again.
  - A connection that verifies closes the dialog, as before, and the Environment Manager shows it as connected.
- `ui/connect_dialog.py`, `RebindDialog`: a header, the rebind text on a warning card, the saved plans that stay blocked on their own card, the sign-in profile and the new org ID, the result line.
- `ConnectionController` records the kind of the last error for each environment (the error class name only), for the technical details.
- Both dialogs draw their icons in the window's skin.
- `scripts/ui_screenshots.py --connect`: the Connect dialog choosing, verifying, confirming the org and stopped with details open, and the Rebind dialog, over synthetic data, in all four skins.

## Out of scope

- The Environment Manager's connected state and its rebind banner: they were redone in INT-058 and stay.
- The certificate (JWT) method: V1, as before.
- A per-check progress from Salesforce while verifying: the services report one result, so the verify step completes as one.
- Disconnect versus delete sign-in: Venkat's call before 0.4.0.

## Constraints

- No new Python library and no new icon file.
- Services, the presenter and the controller's sign-in logic stay (GUI-01); no new Salesforce call; work stays off the window's thread (GUI-04).
- No password or token field (CON-13); the consumer key is never shown in the details.
- Synthetic data only.
- Tests that must not change: `tests/gui/test_connect_dialog.py`, `tests/unit/test_ui_connect_view.py`.

## Decisions made before starting

- The dialog keeps its object names and radio buttons, so the existing tests and the Environment Manager open it as before.
- The verify step completes as one step, since the services report the checks together.

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/connect_view.py
- src/dataloaderpp/ui/connect_dialog.py
- src/dataloaderpp/ui/skins.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_connect_steps.py
- tests/gui/test_connect_redesign.py

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_ui_connect_steps.py | the steps for each method; the track moves through started, browser opened, org reached, confirmed, failed and finished; the technical details for a browser and an sf CLI failure, with no secret in them; the step marks keep contrast in every skin | functions missing |
| tests/gui/test_connect_redesign.py | header with the mark; method cards with only the picked card's fields shown; clicking a card picks it; the certificate card is greyed with a chip; the verifying state hides the choices and marks the steps; a failure shows the stopped step, the result card and the details that open and close; Back returns to the choices; the Rebind dialog's warning card and plans card; icons drawn in the window's skin | dialog parts missing |

## Done when

- [x] The Connect and Rebind dialogs match the layout over synthetic data
- [x] Screenshots in Standard, Dark, High contrast and Glass in `evidence/screenshots/`
- [x] Every skin passes its contrast tests
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
