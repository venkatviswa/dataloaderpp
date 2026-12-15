# INT-023 design: connect, verify, switch and rebind

## Layers

- **core/bindings.py:** `verification_checks(leaf, identity, binding, profile_user_id)` returns four `VerificationCheck` rows (org ID, org type, user, API version) with expected, found and a result of Match, Mismatch or Info. It never raises, so Test connection can show a mismatch instead of only refusing. `RebindNotNeededError` is the words for a rebind that reached the bound org.
- **application/environments/signin.py:**
  - `inspect(profile_id)` signs in with a saved profile and returns a `ConnectionTest` (IDs, type, API version, checks, passed, rebind_needed). It writes nothing except a rotated refresh token after every check passed, and logs IDs only.
  - `rebind(profile_id, confirm=...)` needs an existing binding and refuses, in this order, a wrong org type, the same org (`RebindNotNeededError`) and an org bound to another leaf. Then it asks `confirm`, keeps the rotated token, records the new user ID on the profile and adds binding version n+1 that keeps the old pinned API version. The old binding row stays.
  - `disconnect` and `archive_profile` revoke a browser sign-in's refresh token at Salesforce (best effort) before the keyring entry goes. An `sf` profile has nothing of ours to revoke.
- **application/plans/service.py:** `plans_for_target(client_id, environment_id)` lists every saved plan in the client's active workspaces that writes to the leaf, with its workspace and whether it is approved. A workspace that can't be read is skipped.
- **ui/connect_view.py (Qt-free):** `ConnectionBook` keeps each leaf's state this session (ENV-06), the last checks, whether a rebind is needed and whether the org blocks the app. `ConnectPresenter` holds what the dialogs do. Every failure becomes a state and words: a DataLoader++ error says its own message, anything else (a network failure) says "Couldn't reach Salesforce" and never quotes what it carried.
- **ui/workers.py:** `Worker` runs one job on a plain thread and returns its outcome through a queued signal. `ask(question, default)` runs a question on the window's thread and waits for the answer; after `shutdown` every question returns its default, so a job never waits on a dialog that is gone.
- **ui/connect_dialog.py:** `ConnectionController` owns the worker and outlives the dialogs. The Connect dialog (mockup 04) collects the method and its fields and shows Connecting; the browser prompt and the first-binding confirmation run through `ask`. The Rebind dialog lists the blocked plans and asks for the new org ID typed back.
- **ui/environment_dock.py, environments.py:** with a controller, Connect, Disconnect (after a question), Test connection, View org details and Open query editor work. The details panel shows the state, verified type, org ID, API version, profiles, the last verification (one row per check) and the last message; the pane scrolls. "+ Add profile" opens Connect.
- **ui/shell.py:** the Rebind needed banner under the header, with Review and rebind, and the status bar's Salesforce line.
- **ui/query_page.py, query_view.py:** the Query page's first connect and Check scope run on its worker thread; the banner says "Connecting to …" meanwhile.
- **ui/app.py:** `SavedConnections` is the port; each call opens the registry for that call, so the worker thread has its own SQLite connection.

## Flows

- **Connect:** Connect dialog → `controller.connect_leaf` → book `connecting` → worker signs in → for a first binding the org is typed back on the window's thread → book `connected` → tree shows ✓ Verified, dialog closes. A refusal keeps the dialog open with the reason; a blocked app shows "What to send your admin".
- **Cancel:** the dialog closes at once and the controller stops asking. A first binding is never confirmed after Cancel; a sign-in that still finishes for a bound leaf is archived and its token revoked.
- **Test connection:** worker runs `inspect` → book `tested` → last verification fills. A changed org ID sets Identity mismatch and rebind needed, and the banner appears.
- **Rebind:** banner → Rebind dialog → the new org ID typed back → worker runs `rebind` → binding version n+1 → banner clears. Saved plans stay blocked because each plan's hash binds the old binding ID (`require_approved` raises `PlanChangedError`), so they are made and approved again.
- **Disconnect:** question → worker revokes and removes the saved sign-in → Disconnected. The environment and its binding stay.

## Rules kept

- Selecting a node never signs in, binds or changes source or target (ENV-08, GUI-04); a test proves it.
- No password or token field (CON-13); the consumer key is the External Client App's public client ID and is never kept.
- Tokens never reach the UI or the log; a test scans every label and the log after a browser sign-in.
