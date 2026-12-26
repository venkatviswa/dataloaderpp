# INT-147 gates

Run on Dec 26, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the INT-147 commit.

| Gate | Result |
|---|---|
| Lockfile | updated: `cryptography` 51.0.1 and `cffi` (Venkat: "Yes, add the library", Dec 26) |
| ruff lint and format | ok |
| mypy strict (288 files) | ok, no issues |
| Import contracts (10) | ok, all kept; new contract: only `infrastructure/workspace/sealing.py` imports `cryptography` |
| Tests with coverage | 6,720 passed, 2 skipped, 5 deselected in 704 s |
| Core branch coverage | at least 90% needed; ok |
| Model allowlist, deny-list scan | ok |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI, which checks the new library. |

New tests: `tests/unit/test_sealed_workspace.py` (12: format round trip; wrong key or associated data fails; a changed or cut file fails; the store seals and encrypts new commits; plain copies go on close and on recovery; DuckDB in memory once sealed; a lost key refuses; another workspace's key fails; the state file holds no key; the key is made once and a broken key counts as lost; strict refused for a disk not encrypted and for unknown; sealed stays sealed after strict goes off; a strict client's new workspace is sealed at creation) and one in `tests/unit/test_cli_privacy.py` (strict refused with exit 3 on a disk not confirmed encrypted, nothing changed).

Older tests changed, because strict workspaces are now sealed:

- `tests/unit/_workbench.py`, `test_ui_mask_view.py`, `test_masking_strategies.py`: their workspace stores get an in-memory keyring, as the app's store gets the system keychain.
- `test_cli_privacy.py`: the disk check is a fake that answers encrypted, as the other benches do.
- `test_workspace_store.py`: the layout now has `opened/`, and the migration 5 test drops the new `sealing` table with the others.
- `test_strict_release.py`, the changed-after-approval test: editing the plain copy no longer changes what is read (it is made again from the stored file), so the test now also changes the stored file, which no longer opens, and the load is still refused with no matching approval.

One bug found by those tests and fixed: a workspace sealed while a step held its database open couldn't read its plain copies, because `opened/` wasn't among DuckDB's allowed folders. It is now allowed for every workspace, and a database file left by sealing on Windows is removed the next time the workspace opens.
