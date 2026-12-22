# 0.4.0 run sheet for Venkat

What's left before the v0.4.0 tag that only a person on a real machine can do. Use the made-up test data only (the Dec 17 test-data zip: `data/`, `mappings/`, `recipes/`) and the Developer Edition org, never a client org. Note the result of each part; a short line per part is enough.

## 1. Get the preview builds

From the Preview build run on GitHub (Actions → Preview build → the run → Artifacts):

- Windows: `DataLoaderPP-0.4.0-preview-unsigned-windows-x64.zip` and `SHA256SUMS-windows-x64.txt`
- Mac: `DataLoaderPP-0.4.0-preview-unsigned-macos-arm64.dmg` and `SHA256SUMS-macos-arm64.txt`

Check the download against its checksum file: `certutil -hashfile FILE SHA256` on Windows, `shasum -a 256 FILE` on the Mac. The run also keeps the smoke report, the SBOM and the license notices.

## 2. Packaged run on Windows

1. Unzip anywhere. The build is unsigned, so SmartScreen may stop it: More info, then Run anyway.
2. Start `DataLoaderPP\DataLoaderPP.exe`. Create a workspace and import `data/04_accounts_messy_cp1252.csv` with the encoding set to Windows-1252: 115 rows, 9 columns.
3. In Prepare, use Import recipe to open `recipes/04_accounts_messy.recipe.json`, then run it: 104 rows come out.
4. Quit from the window. Nothing should be left running in Task Manager.
5. In a new terminal: `DataLoaderPP\dlpp.exe --version` prints `dlpp 0.4.0`, and `DataLoaderPP\dlpp.exe` alone prints the welcome in the same terminal.

## 3. Packaged run on the Mac

1. Open the DMG and copy `DataLoaderPP.app` to Applications. It is unsigned: the first time, open it, then allow it in System Settings → Privacy & Security → Open Anyway.
2. While it runs, Cmd-Tab and the menu bar show DataLoader++ with the DL++ icon, not Python.
3. Steps 2 to 4 of the Windows run: 115 rows in, 104 out, quit cleanly.
4. In Terminal: `/Applications/DataLoaderPP.app/Contents/MacOS/dlpp --version` prints `dlpp 0.4.0`.

## 4. One whole load in the Developer Edition org

Set up as the test-data README's "Before you load" says (the `DLPP_Key__c` fields on Account, Contact and Opportunity, and the state code columns if state picklists are on). Then, in the installed app on either machine:

1. Connect the Developer Edition environment and confirm its org.
2. 01 Accounts: Import → Map (Import `mappings/01_accounts_insert.sdl`, or Auto-suggest) → Validate → Load: plan, type the code, Run. Expect 100 created, 0 failed.
3. On the Jobs page, Save results for the successes: one row per account with its new record ID.

## 5. Contacts linked to their accounts by key (INT-116)

Load `data/02_contacts_clean.csv` (250 rows) twice, so each path is tried once. Delete the first 250 contacts in between, or load half the rows each time.

1. From Map: on the AccountId row, set Match parent by to `DLPP_Key__c`, then Validate → Load.
2. From Quick Load: the same picker on its mapping step.

Expect, each time: every contact created under its own account; names in other scripts and accents show correctly in Salesforce.

## 6. Disconnect or Delete for a saved sign-in

This is your choice before the tag. What the app does today:

- **Disconnect** (Environment Manager, on an environment): asks first, then revokes a browser sign-in's saved token at Salesforce where it can and removes it from the keychain. The environment, its org binding, plans and jobs stay; Connect signs in again. A Salesforce CLI sign-in keeps no token in the app, so Disconnect removes nothing there; the CLI keeps its own login.
- **Archive** (environment, family or client): hides it and blocks new operations; jobs, plans and audit links stay; nothing is deleted. It does not remove the saved sign-in from the keychain or revoke it at Salesforce.
- **Delete**: there is none. The registry never deletes; it archives.

The question is whether 0.4.0 keeps Disconnect as the only way to remove a sign-in, or whether Archive should also disconnect, or a Delete should be added.
