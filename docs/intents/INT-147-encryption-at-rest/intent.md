# INT-147: Encryption at rest for strict privacy workspaces

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** ENC-01 to ENC-06, AC-33 (with the departures below)
- **ADRs touched:** DEC-04 (settled for strict workspaces)
- **Size:** one day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none. Turning strict privacy on can now be refused; the refusal shows through
  the Mask page's existing message line and the CLI's error, with no new screen or wording
  on a screen.

## Decision

Venkat, Dec 26, 2026, answering the DEC-04 question: "Yes, add the library". What he said
yes to:

- In a strict privacy workspace (strict on the workspace or on its client), the app refuses
  to work unless the disk the workspace is on is encrypted with BitLocker or FileVault.
- The app encrypts the copies it keeps, with the key in the system keychain. If that key is
  lost, those files can't be opened.
- New library: `cryptography` (Apache-2.0 or BSD-3-Clause), 51.0.1.
- Files are still readable while a job is using them.
- Standard workspaces stay as they are.

His answer covers the local build and that one library, not a push and not DuckDB's httpfs
extension.

## Scope

- **Disk check (ENC-01).** `WorkspaceService` asks the volume probe before it opens, adds
  to, or reads from a strict workspace, and before strict privacy is turned on for a
  workspace. Only `ENCRYPTED` passes; `NOT_ENCRYPTED` and `UNKNOWN` (every Linux disk
  today) refuse with `strict_volume_not_encrypted` (exit 3). Nothing changes on a refusal.
  The answer is kept per folder for the life of the service.
- **Sealing.** The first time a strict workspace passes the check it is sealed, once and
  for good: state migration 15 adds a `sealing` row that can't be deleted or changed, a
  random 32-byte data key goes into the keychain (service
  `dataloaderpp-data/<workspace id>`, account `data-key-v1`), every stored artifact is
  encrypted in place, and `data.duckdb` is removed. Turning strict privacy off later
  leaves the workspace sealed and readable.
- **File format.** `DLPPSEAL`, a format byte, a 12-byte nonce, AES-256-GCM ciphertext
  written in 1 MiB pieces, and the 16-byte tag. The associated data names the workspace
  and the artifact, so a file moved to another artifact or workspace doesn't open. Files
  are written owner-only, synced, then moved into place.
- **New files.** Every artifact committed to a sealed workspace is encrypted before it is
  indexed, and the plain staged file is removed.
- **Reading.** `read_artifact` decrypts in memory. `artifact_path` decrypts to
  `opened/<artifact id>`, checks the recorded sha256, and returns that path, so the
  engines read Parquet and CSV as before. A changed or cut stored file fails the tag and
  reads as `artifact_integrity`.
- **DuckDB.** A sealed workspace's database is in memory, so nothing durable is left in a
  database file. Spill files still go to the workspace's `tmp/` folder, and `opened/` is
  one of the folders DuckDB may read.
- **Plain copies go.** `opened/` is emptied when the workspace is opened (recovery), when
  it is closed, and when job data is purged; while a run holds a job's run lock it is left
  alone.
- **Lost key.** A missing, malformed or wrong-length key refuses with
  `workspace_key_missing` (exit 3). There is no other copy of the key.
- **Clients.** A new workspace of a strict client is sealed when it is made; an existing
  workspace of a client that turns strict is sealed the next time it is used.
- **Boundaries.** Only `infrastructure/workspace/sealing.py` may import `cryptography`
  (a new import-linter contract). Keys go through `KeyringWorkspaceKeys`, on the same
  keyring store as the other secrets. Neither SQLite store holds a key or a marker of
  one.

## Follow-ups after board 44 (Dec 26, 2026)

Venkat, Dec 26, 2026, on board 44 and three choices for strict workspaces: "Yes to both".

- **Refusal wording.** When the client has strict privacy on, turning it off for the
  workspace changes nothing, so the refusal names the client: "turn strict privacy off for
  client <name>. That turns it off for all of its workspaces." When only the workspace has
  it on, the refusal says the files stay encrypted and still open on this computer.
  Turning strict privacy off needs no disk check and never undoes sealing.
- **User-match tables encrypted.** In a sealed workspace each `user-matches/<version>.json`
  is sealed like an artifact (associated data names the workspace and
  `user-matches/<version>`), written from memory with no plain copy on disk. Tables saved
  plain before sealing are encrypted when the workspace is sealed; a plain table found in
  an already sealed workspace (an earlier 0.6.0 build) is encrypted the next time the
  workspace opens, and stays readable until then. Times are kept so "newest first" holds.
- **Query jobs deleted.** In a strict workspace a Bulk query job is deleted at Salesforce
  once every result page is kept (also when it found no rows). A failed, aborted, cancelled
  or incomplete job is not deleted, because its results weren't kept. A failed delete is
  logged as a warning and shown in the Query tool ("At Salesforce") and in
  `dlpp query --bulk` (`deleted_at_salesforce` in JSON); the query's result stands. The
  security test for the query adapter allows exactly this one delete: only the client's
  `delete` sends DELETE, only to a query job's path, and only the service's strict-workspace
  clean-up asks for it after the import. Tested against fakes only.
- **Settings lines (board 44).** Settings has a Privacy and storage card: the data
  folder's disk encryption (FileVault or BitLocker on or off, or Can't tell, which is what
  Linux always shows) with Check again, the active client's strict workspaces (sealed, and
  waiting to seal on next use), where the keys are kept and "Not encrypted yet: Recipes and
  mappings". The Loading card has the checkbox "Delete job data at Salesforce after results
  are saved" for `jobs.delete_job_data`, with where its value came from. Plan this load and
  Quick Load end their settings with the same line, on or off from Settings, or on and
  locked in a strict workspace. Two parts of the board are not built: changing the delete
  for one job (it would add a setting to frozen plans, so saved plans and their approval
  would change), and the locked line in the Load step, which a strict workspace never
  reaches because the Load step's plan is refused there; the service says it where a check
  runs.

## Departures from the spec

- **ENC-02, ENC-03.** The spec asked for an encrypted DuckDB file and Parquet modular
  encryption. DuckDB's encrypted writes need the httpfs extension, which wasn't part of
  his yes, so the database is kept in memory and every stored file is encrypted whole with
  AES-GCM instead.
- **ENC-05.** The spec wraps the data key with a key-encryption key. Here the data key
  goes straight into the keychain, which is itself the protected store; there is no key
  rotation yet.
- **No key backup file.** Decided by Venkat on Dec 26 ("Yes to both", to board 44 and the
  three picks): skipped for now. Losing a strict workspace's keychain entry loses its stored
  files.
- **Not encrypted:** recipes, mappings and manifests stay as they were. User-match files
  are encrypted since the board 44 follow-up.

## What stays readable without the key

- While the workspace is open: the plain copies in `opened/`.
- During an operation: working and spill files in `tmp/`, and the CSV files a Bulk job
  writes while it runs.
- Process memory, and the operating system's swap and hibernation files.
- The user's own source file, and any export they write out.
- After a crash: `opened/` and `tmp/` until the workspace is opened again, when they are
  emptied.

## Platform notes

- `cryptography` 51.0.1 publishes wheels for Apple silicon macOS, Windows and Linux, but
  none for Intel macOS; the app's macOS build already targets Apple silicon.
- Linux has no disk check yet, so a strict workspace can't be used on Linux.

## Out of scope

- A Settings line for disk encryption (the planning table's "Settings line") needs a board
  first.
- Key backup, key rotation, and encrypting recipes and mappings.
