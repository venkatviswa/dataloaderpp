# INT-023: Connect, verify, switch and rebind

- **Release:** 0.3.0 (connected read)
- **SPEC IDs:** ENV-06 (seven connection states in words and a symbol, verified type, last verification, production and read-only), ENV-08 (selection is browsing only; separate source and target with breadcrumbs and verified org IDs; never retarget), ENV-10 (disconnect only by an explicit action), ENV-11 (manual registration, verified connection), ENV-12 (a changed org ID blocks plans; explicit rebind adds a binding version, keeps the old one, and needs fresh approval), CON-04, CON-10 (blocked connected app said plainly), CON-13 (no password or token field), GUI-04 (switching the tree selection never retargets), GUI-05
- **ADRs touched:** none
- **Size:** two days part-time; one commit for the code, one for the docs
- **Status:** done
- **Mockup:** docs/diagrams/mockups/04-connect-verify.md (approved by Venkat on Dec 14 and 15, as drawn)

## Why

The services can sign in, verify and bind (INT-020 to INT-022), but only from the terminal. A consultant needs to do it from the Environment Manager: connect a leaf with the browser or an `sf` alias, see whether it verified and why not, test it again, disconnect it, and, after a sandbox refresh, see which saved plans the new org ID blocks and rebind on purpose. The backlog item from Dec 15 lands here too: disconnecting a browser sign-in revokes its token at Salesforce, not only in the keyring.

## Scope

- `src/dataloaderpp/core/bindings.py`: `VerificationCheck` rows (org ID, org type, user, API version: expected, found, result) and `verification_checks()`, which compares one session's identity with the leaf and its binding without raising; `RebindNotNeededError`.
- `src/dataloaderpp/application/environments/signin.py`:
  - `inspect(profile_id)`: Test connection. Signs in with a saved profile and returns the checks; writes nothing except a rotated refresh token after the checks pass.
  - `rebind(profile_id, *, confirm)`: for a leaf whose org changed. Refuses an unchanged org or one bound to another leaf, asks for the new org to be confirmed, adds binding version n+1 (the old row stays), and records the new user ID on the profile (a refresh makes new user IDs).
  - `disconnect(profile_id)` and `archive_profile(profile_id)`: revoke a browser sign-in's refresh token at Salesforce, best effort, before the keyring entry goes.
- `src/dataloaderpp/application/plans/service.py`: `plans_for_target(client_id, environment_id)`: every saved plan in the client's workspaces that targets the leaf, with its workspace and whether it is approved, so the window can list the plans a rebind leaves behind.
- `src/dataloaderpp/ui/connect_view.py` (Qt-free): `ConnectionBook`, the window's memory of each leaf's state, last checks and whether a rebind is needed, and the words for each failure; `ConnectPresenter` for the dialog.
- `src/dataloaderpp/ui/connect_dialog.py`: the Connect dialog as mockup 04 (browser sign-in first and recommended, `sf` alias second, JWT shown as V1), Connecting with Cancel, the sign-in on a worker thread, the org confirmation for a first binding; the Rebind dialog: blocked plans, the profile, the new org ID typed back.
- `src/dataloaderpp/ui/environments.py`, `environment_dock.py`: Connect, Disconnect, Test connection and View org details work; the details panel shows the real state, verified type, org ID, API version, profiles and the last checks; source and target show the verified org ID.
- `src/dataloaderpp/ui/shell.py`: the Rebind needed banner with Review and rebind.
- `src/dataloaderpp/ui/query_page.py`: Check scope and the first connect run on the worker thread (review nit from INT-025).
- `src/dataloaderpp/ui/app.py`: the port over `bootstrap.signin_service` and `load_services`.

## Out of scope

- Terminal commands for rebind and disconnect: CLI-14 names only `dlpp login` and `dlpp verify`; `dlpp verify` already says a changed org needs a rebind.
- `dlpp plan create` and `dlpp run` (INT-045 part 2) and the Jobs screens: INT-042.
- JWT bearer sign-in (V1, CON-09): shown as V1 and disabled.
- Discovering sandboxes (ENV-11 V1 evaluation); refresh detection with an unchanged org ID (needs refresh dates from the org; recorded in BACKLOG).
- Deleting a stored sign-in as a separate action from disconnecting (open note on mockup 04): Disconnect removes the saved sign-in, as `dlpp connection disconnect` does.

## Constraints

- No new library. No password or token field anywhere (CON-13). Tokens never reach logs, the UI or a file.
- Selecting a tree node never signs in, never binds and never changes source or target (ENV-06, ENV-08).
- A first binding and a rebind each need the person to confirm the org; nothing is written otherwise.
- The ui layer reaches only presenters and ports (GUI-01).
- Tests that must not change: every existing test. Assertions that may change, and why: the dock and details tests that expect sign-in actions to be disabled with "Arrives with sign-in in 0.3.0", since they now work when the window has a connection port.

## Decisions made before starting

- Browser sign-in first and recommended, `sf` CLI second (mockup 04, approved Dec 15; DEC-05 recorded Dec 14).
- Rebind is one review screen that lists every blocked plan (mockup 04, approved Dec 15).
- A rebind keeps the binding's pinned API version; plans stay blocked by their hash, which binds the old binding ID, until they are made and approved again.
- Connection state lives in the window's memory: a leaf with a profile shows Disconnected after a restart until it is tested or used.

## Open questions

- [x] Order of sign-in methods and the rebind screen: answered by the approval of mockup 04.
- [x] Disconnect versus delete stored sign-in (open note on mockup 04): deferred. Built as one action (Disconnect revokes and removes the saved sign-in, and keeps the profile); a separate Delete is in BACKLOG for Venkat to decide.

## Files that change

- src/dataloaderpp/core/bindings.py
- src/dataloaderpp/application/environments/signin.py
- src/dataloaderpp/application/environments/__init__.py
- src/dataloaderpp/application/plans/service.py
- src/dataloaderpp/application/plans/__init__.py
- src/dataloaderpp/ui/connect_view.py
- src/dataloaderpp/ui/connect_dialog.py
- src/dataloaderpp/ui/workers.py
- src/dataloaderpp/ui/environments.py
- src/dataloaderpp/ui/environment_dock.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/skins.py
- src/dataloaderpp/ui/query_view.py
- src/dataloaderpp/ui/query_page.py
- src/dataloaderpp/ui/app.py
- tests/unit/*
- tests/gui/*
- tests/security/*
- tests/integration/*

## Departures

- `bootstrap.py` and `ui/components.py` did not need to change: the window's port (`SavedConnections` in `ui/app.py`) opens `signin_service` and `load_services` per call, and the dialogs use the existing components. `ui/workers.py` (one background job, and questions from it to the person) and `ui/query_view.py` (the Query page's connect split into choose, open and opened) were added to the list while building.
- Mockup 04 says "Target can't be a production org in 0.4.0". No SPEC rule says so (ENV-08 and LOAD-04 allow a production target with typed confirmation), so the window says "Production · read-only" in words and does not refuse.
- Cancel during a browser sign-in can't stop the browser's wait (the loopback receiver has no cancel hook). The dialog closes at once; a first binding is never confirmed after Cancel, and a sign-in that still finishes for a bound leaf is removed and its token revoked.
- "+ Add profile" opens Connect. A second profile of the same method is refused by the existing profile-name rule ("sf CLI" and "Browser" are the default names), with words that say so; naming profiles in the dialog is in BACKLOG.
- The Query page's connect and the dock's connections are separate this release: a read on the Query page does not change a leaf's state in the tree.
- Mockup 04 draws the last verification as a four-column table. The context pane is about 250 px wide, so the screenshots showed the Found and Result columns cut off and the window grew past 900 px. Each check is now one row, its name and result on a line with what was expected and found under it, and the details pane scrolls so the window keeps its minimum height.
- The Connect dialog is the first window with radio buttons; the dark skins drew the chosen one fainter than the others. `ui/skins.py` gained radio-button styles in every skin (an accent dot for the chosen one).
