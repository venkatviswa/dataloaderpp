# 0.4.0 run sheet for Venkat

> Replaced by [run-sheet-0.6.0.md](run-sheet-0.6.0.md). There was no 0.4.0 tag: on December 26, 2026 Venkat chose 0.6.0 as the first tag, and these runs were not done. Kept as a record.

What's left before the v0.4.0 tag that only a person on a real machine can do. Each step has a number, what to do and what you should see. Record each result as Pass, Fail or Skip on the private test page in the build task, which holds the same steps; when you're done, say "results are in" in the chat or on the task and send screenshots of any failure there.

Use the made-up test data only (the Dec 17 test-data zip: `data/`, `mappings/`, `recipes/`) and the Developer Edition org, never a client org.

## S. Get ready

Once, before the runs. Use the made-up test data and your Developer Edition org only, never a client org.

- **S1 Download the Windows build.** On github.com, signed in, open venkatviswa/dataloaderpp › Actions › Preview build. Open the newest run on build/0.1.0-foundation and download dataloaderpp-preview-windows-latest from Artifacts. *You should see:* A zip holding DataLoaderPP-0.4.0-preview-unsigned-windows-x64.zip, SHA256SUMS-windows-x64.txt, an SBOM, the license notices and a smoke report. GitHub keeps them for 30 days.
- **S2 Download the Mac build.** From the same run, download dataloaderpp-preview-macos-latest. *You should see:* A zip holding DataLoaderPP-0.4.0-preview-unsigned-macos-arm64.dmg and SHA256SUMS-macos-arm64.txt, with the same extra files.
- **S3 Check the checksums.** Windows, in PowerShell in the download folder: certutil -hashfile DataLoaderPP-0.4.0-preview-unsigned-windows-x64.zip SHA256. Mac, in Terminal: shasum -a 256 DataLoaderPP-0.4.0-preview-unsigned-macos-arm64.dmg. *You should see:* The 64 characters printed match that file's line in its SHA256SUMS file (certutil prints them in groups; letters may differ only in case).
- **S4 Unzip the test data.** Unzip the Dec 17 test data zip (dataloaderpp-test-data-2026-12-17.zip) on each machine. *You should see:* Folders data, mappings and recipes. The files used below: data/01_accounts_clean.csv, data/02_contacts_clean.csv, data/04_accounts_messy_cp1252.csv, recipes/04_accounts_messy.recipe.json, mappings/01_accounts_insert.sdl.
- **S5 Check the key field in the org.** In your Developer Edition org: Setup › Object Manager › Account › Fields & Relationships. Do the same for Contact. *You should see:* A field DLPP Key (DLPP_Key__c), Text(20), External ID and Unique, on both. If it's missing, create it with those settings and give your profile edit access.
- **S6 Clear the Dec 17 records.** Setup › Mass Delete Records › Mass Delete Accounts. Criteria: DLPP Key starts with ACC-. Search, tick all, Delete. Then Mass Delete Contacts with DLPP Key starts with CON-. *You should see:* No accounts or contacts with those keys are left, so the loads below create new records instead of failing as duplicates. Mass Delete Accounts takes their contacts too. Skip this if the org has none.

## W. Packaged run on Windows

On the Windows machine.

- **W1 Unzip the app.** Unzip DataLoaderPP-0.4.0-preview-unsigned-windows-x64.zip anywhere, such as the Desktop. *You should see:* A DataLoaderPP folder holding DataLoaderPP.exe and dlpp.exe.
- **W2 Open it the first time.** Double-click DataLoaderPP\DataLoaderPP.exe. *You should see:* SmartScreen shows "Windows protected your PC". Choose More info, then Run anyway. The app opens on Home, titled DataLoader++.
- **W3 Import the cp1252 file.** Make a new workspace (any name). Import data/04_accounts_messy_cp1252.csv and pick the encoding Windows (cp1252). *You should see:* 115 rows and 9 columns, delimiter semicolon, and accented names read correctly.
- **W4 Run the recipe.** Go to Prepare. Use Import recipe to open recipes/04_accounts_messy.recipe.json, then Replay all, and confirm when it asks before dropping rows. *You should see:* 104 rows come out: 4 set aside by revenue and 2 by employees.
- **W5 Quit cleanly.** Quit from the window. *You should see:* No DataLoaderPP left in Task Manager.
- **W6 Check the command line version.** In a new terminal, in the folder that holds DataLoaderPP: .\DataLoaderPP\dlpp.exe --version *You should see:* It prints dlpp 0.4.0.
- **W7 Check the command line welcome.** Run .\DataLoaderPP\dlpp.exe with nothing after it. *You should see:* The welcome and first commands print in the same terminal, not a new window.

## M. Packaged run on the Mac

On the Mac.

- **M1 Install the app.** Open the downloaded disk image and drag DataLoaderPP.app to Applications. *You should see:* DataLoaderPP is in Applications.
- **M2 Open it the first time.** Open DataLoaderPP from Applications. *You should see:* macOS says it can't check the app for malware, with Done and Move to Trash. Choose Done, then System Settings › Privacy & Security, scroll to the message about DataLoaderPP and choose Open Anyway, then your password. The app opens on Home.
- **M3 Check the app's name and icon.** While it runs, press Cmd-Tab and look at the menu bar. *You should see:* DataLoader++ with the DL++ icon, not Python.
- **M4 Import the cp1252 file.** Make a new workspace (any name). Import data/04_accounts_messy_cp1252.csv and pick the encoding Windows (cp1252). *You should see:* 115 rows and 9 columns, delimiter semicolon.
- **M5 Run the recipe.** Prepare › Import recipe › recipes/04_accounts_messy.recipe.json › Replay all, and confirm. *You should see:* 104 rows come out.
- **M6 Quit cleanly.** Press Cmd-Q. *You should see:* No DataLoaderPP left in Activity Monitor.
- **M7 Check the command line.** In Terminal: /Applications/DataLoaderPP.app/Contents/MacOS/dlpp --version *You should see:* It prints dlpp 0.4.0. If macOS blocks dlpp, allow it in Privacy & Security the same way, then note that here.

## L. Load 100 Accounts into your Developer Edition org

In the installed app, on either machine. Pick the machine at the top of the page first.

- **L1 Connect the org.** Open Environments at the top. Pick your Developer Edition environment, or Add environment if this install doesn't show it, then Connect and sign in. *You should see:* The org ID shown is your Developer Edition's, and the environment reads Connected.
- **L2 Import the accounts.** Make a workspace for that environment. Import data/01_accounts_clean.csv. *You should see:* 100 rows and 15 columns, delimiter comma.
- **L3 Map.** Go to Map: Account, Insert. Press Load fields if no fields are listed. Use Import to open mappings/01_accounts_insert.sdl, or Auto-suggest then Keep all suggestions. If state picklists are on in the org, set the BillingState column to Not mapped. Save mapping. *You should see:* Each column you kept fills a field, DLPP_Key__c included, and the mapping saves as v1.
- **L4 Validate.** Go to Validate and press Run checks. *You should see:* 100 rows ready and nothing blocked. Continue to Load is on.
- **L5 Plan, approve and run.** Press Continue to Load. In Plan this load press Check and plan, type the code it shows, then press Run insert on your environment. *You should see:* The job ends with 100 created and 0 failed, on REST Collections. Job history shows the job without leaving the page.
- **L6 Save the successes.** On the job, press Save successes… and save a CSV. *You should see:* A file with 100 rows, each with its new record ID (starting 001) and whether it was created.
- **L7 Check in Salesforce.** Open the Accounts tab in the org. *You should see:* 100 accounts with keys ACC-0001 to ACC-0100.

## C. Contacts linked to their accounts by key

After part L, with the same org. The 250 contacts are loaded twice: once from Map, then once from Quick Load.

- **C1 Import the contacts.** In the workspace from part L, Import data/02_contacts_clean.csv. *You should see:* 250 rows and 13 columns.
- **C2 Map with Match parent by.** Map: Contact, Insert, Auto-suggest, Keep all suggestions. On the row where Account_Key fills AccountId, set Match parent by to DLPP Key (Account). If state picklists are on, set MailingState to Not mapped. Save mapping. *You should see:* No row says Pick how, and the details show the header Account.DLPP_Key__c.
- **C3 Validate.** Run checks. *You should see:* 250 rows ready; every account key is found in the org.
- **C4 Load.** Continue to Load, Check and plan, type the code, Run. *You should see:* 250 created and 0 failed.
- **C5 Check in Salesforce.** Open three of the accounts. *You should see:* Each has its own contacts. Names in Chinese, Korean, Arabic, Cyrillic, Greek and with accents look right.
- **C6 Clear the contacts.** Setup › Mass Delete Records › Mass Delete Contacts, DLPP Key starts with CON-, tick all, Delete. *You should see:* The 250 contacts are gone, and the accounts stay.
- **C7 Quick Load with Match parent by.** Open Quick Load. Target: your environment, Contact, Insert. File: data/02_contacts_clean.csv. Mapping: Account_Key fills AccountId with Match parent by DLPP Key (Account); MailingState Not mapped if state picklists are on. Check, then Approve and run with the code. *You should see:* 250 created and 0 failed.
- **C8 Check in Salesforce again.** Open the same three accounts. *You should see:* Each has its contacts again.

## If a step fails

Mark it Fail on the page with a line on what happened, and send a screenshot in the chat or on the task. Say which step and which machine. If the app shows an error code or a job ID, include it; never send client data.

## Not a test: Disconnect or Delete for a saved sign-in

This is your choice before the tag. What the app does today:

- **Disconnect** (Environment Manager, on an environment): asks first, then revokes a browser sign-in's saved token at Salesforce where it can and removes it from the keychain. The environment, its org binding, plans and jobs stay; Connect signs in again. A Salesforce CLI sign-in keeps no token in the app, so Disconnect removes nothing there; the CLI keeps its own login.
- **Archive** (environment, family or client): hides it and blocks new operations; jobs, plans and audit links stay; nothing is deleted. It does not remove the saved sign-in from the keychain or revoke it at Salesforce.
- **Delete**: there is none. The registry never deletes; it archives.

The question is whether 0.4.0 keeps Disconnect as the only way to remove a sign-in, or whether Archive should also disconnect, or a Delete should be added.
