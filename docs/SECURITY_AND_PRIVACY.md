# Security and privacy

How DataLoader++ signs in, keeps data, and makes sure a load goes where you meant. The design and the tests behind each control are in the [threat model](THREAT_MODEL.md). To report a vulnerability privately, see [SECURITY.md](../SECURITY.md).

## Sign-in and tokens

- There is no username and password sign-in. DataLoader++ never asks for your Salesforce password.
- **Browser sign-in (OAuth PKCE)** with an External Client App that the org's admin set up. The refresh token is kept in the operating system's secure store: the macOS Keychain, the Windows Credential Manager or the Secret Service on Linux. If no secure store is available, sign-in is refused; there is never a fallback to a file. The access token is kept in memory only.
- **Salesforce CLI sign-in.** `sf` keeps its own sign-in. DataLoader++ asks it for an access token, holds that in memory for the session only, and never reads the CLI's own files.
- Every token, code and verifier is registered with the log redactor as soon as it is known, so no log line can carry it.
- `dlpp` refuses any command-line argument that looks like a secret, before anything runs.

## The right org

- Each environment is bound to its org ID and user the first time you connect. Every later connect, switch and rebind checks them again and refuses a mismatch.
- Loads to a production environment need "I understand this is a production load" ticked (or `yes` typed at the terminal) as well as the short code, and the approval record keeps that it was ticked (INT-148). Any environment can be set read-only, and a read-only environment refuses every load. Strict workspaces never load to production.
- Right before the first request of a load, the org and user are checked again.

## Loads

- Every load runs from a **frozen plan**: the table, the mapping version, the target, the operation, the API and the load settings, with a hash of all of it.
- A person **approves** the plan by typing its phrase. The approval is tied to that plan's hash.
- **Right before the first request**, inside the job's run lock, the plan and its approval are checked again against the current sign-in, the table's bytes are hashed again and must match the checksum the plan froze, and the mapping, the object and the operation must be the ones approved. Then the exact requests are built and **bound to the job**: the row identities, the target and a hash of every request body. A later send of the same job must build the same requests.
- Loads of up to and including 2,000 records use REST Collections; larger loads use Bulk API 2.0. The choice is recorded in the plan and isn't changed at send time.

## Recovery and cancel

- A job is marked as submitted in its journal **before** its first request, so it is never sent a second time, whatever happens to the app.
- If the app stops while a REST Collections job is sending, or a request gets no answer, the job is marked **Unknown**. Nothing is resent. The rows already answered and the rows never sent are kept, and you reconcile the job before any retry.
- A Bulk API 2.0 job that was still running when the app stopped stays Running in its journal. It is never aborted or sent again for that. Watching it again from the app after a restart is not built yet ([Roadmap](ROADMAP.md)).
- **Cancel** works for running Bulk API 2.0 jobs: the Salesforce job is aborted at the next check, rows Salesforce already processed stay processed, and the results are collected as usual. REST Collections jobs have no cancel.
- A retry is a new table of only the rows certainly not in Salesforce, and goes through a new plan and a new approval.

## Your data

- Files, tables, profiles and results stay on your machine, in a data folder that only your user account can read.
- The app doesn't encrypt an ordinary workspace; it warns you when the disk isn't encrypted. A strict privacy workspace needs BitLocker or FileVault, and the app also encrypts its stored files with AES-256-GCM, with the key in the system keychain (INT-147). Encryption of every workspace is planned before 1.0.
- The Mask step makes a masked copy of a table, with made-up values, and its privacy gate checks the copy before it can be approved (0.6.0). An export of anything but an approved masked table holds real values and says so.
- In a strict privacy workspace only an approved masked table, or Validate's clean rows or a retry table cut from one, can be exported to a file, plain or load-ready; anything else is refused before a file is written (INT-151). A job's saved successes and failures files are not checked: in a strict workspace a job can only load an approved masked table. The Query page's Copy button still copies values.
- Logs carry IDs, counts and error codes, never record values or secrets.
- Seeing a failed row's values in the app needs a confirmation each time, shows at most 200 rows and is logged without the values.
- DataLoader++ has no telemetry or analytics.

## Reporting a bug

Use made-up data for demos and bug reports. Never attach client data, org IDs or tokens to an issue.
