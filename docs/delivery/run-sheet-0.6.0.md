# DataLoader++ 0.6.0 run sheet

A copy of the 0.6.0 test page, with the same step numbers. Use the made-up test files and a Developer Edition only, never a client org.

Draft: steps marked Draft haven't been matched to the finished build.

"Only on your machine" marks a result that needs a live org, a packaged app or a real disk, so it couldn't be checked while writing this.

## S. Get ready

Once, before anything else. Use the made-up files and your Developer Edition org only, never a client org.

### S1 Download the two builds (Draft)

- **Do:** On github.com, signed in, open the dataloaderpp repo › Actions › Preview build. Open the newest run for 0.6.0 and download the Windows and Mac files from Artifacts.
- **You should see:** Two zips. The Windows one holds DataLoaderPP-0.6.0-preview-unsigned-windows-x64.zip, the Mac one holds DataLoaderPP-0.6.0-preview-unsigned-macos-arm64.dmg. Each has its own SHA256SUMS file.

### S2 Check the checksums (Draft)

- **Do:** In the download folder, run the line for each machine: PowerShell on Windows, Terminal on the Mac.
- **You should see:** The 64 characters match that file's line in its SHA256SUMS file. Capital and small letters don't matter.

Windows:

```
certutil -hashfile DataLoaderPP-0.6.0-preview-unsigned-windows-x64.zip SHA256
```

Mac:

```
shasum -a 256 DataLoaderPP-0.6.0-preview-unsigned-macos-arm64.dmg
```

### S3 Unzip the test files

- **Do:** Unzip dataloaderpp-test-data-0.6.0.zip on each machine.
- **You should see:** Folders data, mappings, recipes, policies, fixtures and practice, and a README that says what each file is for.

### S4 Check the key field in the org

- **Do:** In your Developer Edition org, open Setup › Object Manager › Account › Fields & Relationships. Do the same for Contact.
- **You should see:** A field DLPP Key (DLPP_Key__c), Text(20), External ID and Unique, on both. If it's missing, create it with those settings and give your profile edit access.

### S5 Clear old test records

- **Do:** Setup › Mass Delete Records › Mass Delete Accounts, with DLPP Key starts with ACC. Search, tick all, Delete. Then Mass Delete Contacts with DLPP Key starts with CON-.
- **You should see:** No accounts or contacts with those keys are left. Skip this if the org has none.

## W. First open and quick checks on Windows

On the Windows machine.

### W1 Unzip the app (Only on your machine)

- **Do:** Unzip DataLoaderPP-0.6.0-preview-unsigned-windows-x64.zip to the Desktop.
- **You should see:** A DataLoaderPP folder holding DataLoaderPP.exe and dlpp.exe.

### W2 Open it the first time (Only on your machine)

- **Do:** Double-click DataLoaderPP.exe.
- **You should see:** SmartScreen shows "Windows protected your PC". Choose More info, then Run anyway. The app opens on Home, titled DataLoader++.

### W3 Import the cp1252 file

- **Do:** Make a new workspace with any name. Import data/04_accounts_messy_cp1252.csv and pick the encoding Windows (cp1252).
- **You should see:** 115 rows and 9 columns, semicolon as the delimiter, and accented names read correctly.

### W4 Run the recipe

- **Do:** In Prepare, use Import recipe to open recipes/04_accounts_messy.recipe.json. Press Replay all and confirm when it asks.
- **You should see:** 104 rows come out: 5 repeats removed, 4 set aside by revenue and 2 by employees.

### W5 Quit cleanly (Only on your machine)

- **Do:** Close the window.
- **You should see:** No DataLoaderPP left in Task Manager.

### W6 Check the command line (Draft)

- **Do:** In a new PowerShell window, run both lines. Change the first if you unzipped the app somewhere else. The short name dlpp works in that window until you close it.
- **You should see:** The second line prints dlpp 0.6.0 in the same window.

```
Set-Alias dlpp "$HOME\Desktop\DataLoaderPP\dlpp.exe"
```

```
dlpp --version
```

### W7 Look at the welcome text

- **Do:** Type dlpp with nothing after it.
- **You should see:** The welcome and first commands print in the same terminal, not a new window.

## M. First open and quick checks on the Mac

On the Mac. It needs Apple silicon and macOS 14 or later.

### M1 Install the app (Only on your machine)

- **Do:** Open the disk image and drag DataLoaderPP.app to Applications.
- **You should see:** DataLoaderPP is in Applications.

### M2 Open it the first time (Only on your machine)

- **Do:** Open DataLoaderPP from Applications. When macOS stops it, choose Done, then System Settings › Privacy & Security, and Open Anyway beside the message about DataLoaderPP.
- **You should see:** macOS asks for your password, then the app opens on Home.

### M3 Check the name and icon (Only on your machine)

- **Do:** While it runs, press Cmd-Tab and look at the menu bar.
- **You should see:** DataLoader++ with the DL++ icon, not Python.

### M4 Import the cp1252 file

- **Do:** Make a new workspace with any name. Import data/04_accounts_messy_cp1252.csv and pick the encoding Windows (cp1252).
- **You should see:** 115 rows and 9 columns, with a semicolon as the delimiter.

### M5 Run the recipe

- **Do:** Prepare › Import recipe › recipes/04_accounts_messy.recipe.json › Replay all, and confirm.
- **You should see:** 104 rows come out.

### M6 Quit cleanly (Only on your machine)

- **Do:** Press Cmd-Q.
- **You should see:** No DataLoaderPP left in Activity Monitor.

### M7 Check the command line (Draft)

- **Do:** In a new Terminal window, run both lines. The short name dlpp works in that window until you close it.
- **You should see:** The second line prints dlpp 0.6.0. If macOS blocks dlpp, allow it in Privacy & Security the same way and note it here.

```
alias dlpp=/Applications/DataLoaderPP.app/Contents/MacOS/dlpp
```

```
dlpp --version
```

## L. Load 100 Accounts

The core path, in the installed app, on either machine. Pick the machine at the top of the page first.

### L1 Connect the org (Only on your machine)

- **Do:** Open Environments at the top. Pick your Developer Edition environment, or press Add environment if this install doesn't show it. Press Connect and sign in.
- **You should see:** The org ID is your Developer Edition's, and Verified type says Developer.

### L2 Import the accounts

- **Do:** Make a workspace for the client that holds that environment. Import data/01_accounts_clean.csv.
- **You should see:** 100 rows and 15 columns, with a comma as the delimiter.

### L3 Map

- **Do:** In Map choose Account and Insert, and press Load fields if none are listed. Press Import and open mappings/01_accounts_insert.sdl. If state picklists are on in the org, set BillingState to Not mapped. Save the mapping.
- **You should see:** Each column you kept fills a field, DLPP_Key__c included, and the mapping saves as v1.

### L4 Validate

- **Do:** In Validate, press Run checks.
- **You should see:** 100 rows ready and nothing blocked. Continue to Load is on.

### L5 Plan, approve and run (Only on your machine)

- **Do:** Press Continue to Load, then Check and plan. Type the code it shows and press Run insert.
- **You should see:** 100 created and 0 failed, on REST Collections. The job shows in the list without leaving the page.

### L6 Save the successes (Only on your machine)

- **Do:** On the job, press Save successes… and save a CSV.
- **You should see:** 100 rows, each with a new record ID that starts with 001.

### L7 Check with a query (Only on your machine)

- **Do:** Open Query and run the line below against your org.
- **You should see:** 100 accounts, with keys from ACC-0001 to ACC-0100.

```
SELECT Name, DLPP_Key__c FROM Account WHERE DLPP_Key__c LIKE 'ACC-%' ORDER BY DLPP_Key__c
```

## C. Load 250 Contacts under their accounts

After part L, with the same org. The contacts go in twice: from Map, then from Quick Load.

### C1 Import the contacts

- **Do:** In the same workspace, import data/02_contacts_clean.csv.
- **You should see:** 250 rows and 13 columns.

### C2 Match each parent by key

- **Do:** In Map choose Contact and Insert, Auto-suggest, then Keep all suggestions. Where Account_Key fills AccountId, set Match parent by to DLPP Key (Account). If state picklists are on, set MailingState to Not mapped. Save.
- **You should see:** No row says Pick how, and the details show the header Account.DLPP_Key__c.

### C3 Validate with parent lookups (Only on your machine)

- **Do:** In Validate, tick Look up parent keys in the org and press Run checks.
- **You should see:** 250 rows ready. Every account key is found in the org.

### C4 Load (Only on your machine)

- **Do:** Continue to Load, Check and plan, type the code, Run insert.
- **You should see:** 250 created and 0 failed.

### C5 Look at them in Salesforce (Only on your machine)

- **Do:** Open three of the accounts.
- **You should see:** Each has its own contacts. Names in Chinese, Korean, Arabic, Cyrillic and Greek, and names with accents, look right.

### C6 Clear the contacts (Only on your machine)

- **Do:** Setup › Mass Delete Records › Mass Delete Contacts, with DLPP Key starts with CON-.
- **You should see:** The 250 contacts are gone and the accounts stay.

### C7 Do it again with Quick Load (Only on your machine)

- **Do:** Open Quick Load. Choose your environment, Contact and Insert, then data/02_contacts_clean.csv. Set the parent match and MailingState as in C2. Run the check, type the code and run.
- **You should see:** 250 created and 0 failed, each under its own account.

## R. Where the rows went

The messy accounts file loses rows at every stage, so the two charts have something to show. Use the workspace from part L.

### R1 Import and clean the messy file

- **Do:** Import data/04_accounts_messy_cp1252.csv as Windows (cp1252). In Prepare, import recipes/04_accounts_messy.recipe.json and press Replay all.
- **You should see:** 115 rows go in and 104 come out.

### R2 Map and validate

- **Do:** In Map choose Account and Insert, import mappings/04_accounts_messy_insert.sdl and save. In Validate, press Run checks.
- **You should see:** 99 ready and 5 blocked: 3 blank names and 2 names that are too long. 3 rows carry a warning for the industry "Space Mining". If your org restricts Industry values, those 3 are blocked too; note it here.

### R3 Load the good rows (Only on your machine)

- **Do:** Press Exclude affected rows, then Continue to Load. Check and plan, type the code, Run insert.
- **You should see:** 97 created and 2 failed. The failures are the keys ACCM-0012 and ACCM-0070, which the file uses twice.

### R4 Read the Waterfall chart (Draft)

- **Do:** On the job, open the Where rows went tab.
- **You should see:** It opens on Waterfall: 115 rows at the start and 97 loaded, 18 lost in all. The drops are 5 repeats, 6 set aside by the recipe, 5 blocked and 2 failed at Salesforce.

### R5 Switch to Reasons (Draft)

- **Do:** Pick the Reasons radio button.
- **You should see:** One ranked list, largest first, with the stage each loss happened in. The counts add up to the same 18.

### R6 Follow a drop to its rows (Draft)

- **Do:** Use Open blocked rows and Review in Advisor from the tab, then Create retry table.
- **You should see:** Each opens the right rows, and the retry table holds 2 rows.

### R7 See a tiny drop beside a huge one

- **Do:** In the terminal where dlpp works, go to the unzipped test files folder and run the lines in order. Swap TABLE for the table ID the import prints, and NEW for the one the recipe prints.
- **You should see:** The import says 2,000 rows. The trace says 800 duplicates removed, 1 row set aside, 1,199 at the end, and "every row is accounted for".

```
dlpp workspace create "Trace test" --unassigned
```

```
dlpp import data/14_accounts_many_repeats.csv --workspace "Trace test" --unassigned
```

```
dlpp recipe run recipes/14_accounts_many_repeats.recipe.json TABLE --workspace "Trace test" --unassigned
```

```
dlpp trace NEW --workspace "Trace test" --unassigned
```

## D. Download the file for another tool

For when you'd rather load the checked rows with something else.

### D1 Download the contacts (Draft)

- **Do:** In Validate, pick the 02 contacts table and its mapping, and press Run checks. Press Download load-ready CSV, beside Continue to Load.
- **You should see:** A CSV with 250 rows. Its headers are Salesforce field names, and the parent column reads Account.DLPP_Key__c.

### D2 Download a file with blocked rows (Draft)

- **Do:** Do the same for the cleaned 04 accounts table and its mapping.
- **You should see:** 99 rows in the CSV. A second file beside it lists the 5 rows left out, with the reason for each.

### D3 Try the file in your other tool (Draft, Optional)

- **Do:** Open the first CSV in the loader you normally use, up to its mapping screen. You don't need to load it.
- **You should see:** The headers match Contact fields by themselves, and names in other scripts read correctly.

## B. A large load, and closing the app in the middle

File 15 has 2,050 tiny contacts, just enough for the app to pick Bulk API by itself.

### B1 Make room in the org (Only on your machine)

- **Do:** Mass delete the accounts with DLPP Key starts with ACC, which takes their contacts too. Then open Setup › Storage Usage.
- **You should see:** At least 4.2 MB of data storage is free. If it isn't, skip this part and say so in the note.

### B2 Turn on job data delete

- **Do:** In Settings › Loading, tick Delete job data at Salesforce after results are saved.
- **You should see:** It was off to start with, and it stays on when you leave the page and come back.

### B3 Import, map and check

- **Do:** Import data/15_contacts_bulk_2050.csv. In Map choose Contact and Insert, import mappings/15_contacts_bulk_insert.sdl and save. In Validate, press Run checks.
- **You should see:** 2,050 rows and 3 columns, 2,050 ready.

### B4 Load through Bulk API (Only on your machine)

- **Do:** Continue to Load, Check and plan. Read the plan, type the code and run.
- **You should see:** The plan says Bulk API 2.0. The job ends with 2,050 created and 0 failed.

### B5 Check the job data is gone (Only on your machine)

- **Do:** In the org, open Setup › Bulk Data Load Jobs. Back in the app, save the successes.
- **You should see:** The job is no longer listed in Salesforce, and the app still gives you all 2,050 rows.

### B6 Clear the contacts (Only on your machine)

- **Do:** In the org, open Developer Console › Debug › Open Execute Anonymous Window. Paste the line and press Execute.
- **You should see:** A query for keys that start with BULK- finds no contacts.

```
delete [SELECT Id FROM Contact WHERE DLPP_Key__c LIKE 'BULK-%'];
```

### B7 Close the app in the middle of a load (Draft)

- **Do:** Load the same table again. Quit the app as soon as the job says it's running at Salesforce.
- **You should see:** The app closes. Salesforce carries on with the job by itself.

### B8 Keep watching (Draft)

- **Do:** Open the app and the job. Press Keep watching.
- **You should see:** The job first reads "Running at Salesforce, not watched". After you press, the results download when Salesforce finishes, with no new sign-in, and it ends with 2,050 created. If you closed it before the upload was done, the rows read as not sent, and Create retry table picks them up.

### B9 Lose the network at the wrong moment (Draft, Optional)

- **Do:** Clear the contacts as in B6. Plan the load again, turn Wi-Fi off, press Run, then quit. Turn Wi-Fi on and open the app.
- **You should see:** If the job never got a number from Salesforce, it reads "Failed, rows not sent" and says none reached Salesforce. Create retry table offers all 2,050 rows.

### B10 Clear up (Only on your machine)

- **Do:** Run the line from B6 again, and set job data delete the way you want it.
- **You should see:** No contacts with keys that start with BULK- are left.

## P. Find and mask private fields

Use a new workspace called Masking test, in the client that holds your Developer Edition. Nothing in this part is sent to Salesforce.

### P1 Bring in a draft policy

- **Do:** Import data/11_claims.csv: 300 rows and 7 columns. Open Mask › Policy, press Import policy file… and open policies/practice-health-draft.toml. Press Make the key.
- **You should see:** "practice-health v1 · Draft", and the key reads "in the keychain".

### P2 Scan and mask the claims

- **Do:** On Fields, choose the object Claim__c and press Scan table. Press Run masking.
- **You should see:** 7 of 7 fields covered. Then "5 masked, 1 kept, 1 dropped" and 300 rows in a new table.

### P3 Check that a draft can't approve

- **Do:** On Gate, press Check with the privacy gate.
- **You should see:** Every check passes, but Approve stays off: "A draft policy can't approve a table: review it and set Strict sandbox."

### P4 Switch to the reviewed policy

- **Do:** On Policy, import policies/practice-health-reviewed.toml.
- **You should see:** "practice-health v2 · Strict sandbox", and the gate says it needs checking again.

### P5 Scan the members file

- **Do:** Import data/10_members.csv: 200 rows and 16 columns. In Mask, check that it's the table shown, choose the object Contact and press Scan table.
- **You should see:** 15 of 16 fields covered. The side panel shows an SSN only as 999-99-9999, never a value from the file.

### P6 Look for what it can't find

- **Do:** Read the Found as column.
- **You should see:** Names, dates of birth, SSNs, emails, phones and addresses are found, and Primary_Condition__c is found as a health condition or diagnosis. Plan_Name__c and Emergency_Contact__c are not, so the policy has to name those fields.

### P7 Decide the field the policy missed

- **Do:** Pick Emergency_Contact__c. Set it to Direct identifier and Made-up full name, then press Save to policy.
- **You should see:** 16 of 16 fields covered, and the policy is now version 3.

### P8 Run out of approved SSNs

- **Do:** On Policy, press Add fixture file… and open fixtures/practice-ssns-too-few.toml. Press Run masking.
- **You should see:** It stops: SSN__c has 200 distinct values but the set holds 50. No table is made.

### P9 Mask the members

- **Do:** Add fixtures/practice-ssns-250.toml and press Run masking again.
- **You should see:** "13 masked, 2 kept, 1 dropped" and 200 approved fixtures used.

### P10 Look at the masked rows

- **Do:** Open the new table.
- **You should see:** New names, emails that end in example.invalid, SSNs that start with 666-00, and no Clinical_Notes__c column. No row keeps its own name.

### P11 Approve it

- **Do:** On Gate, press Check with the privacy gate. Type your name, tick "I reviewed every field marked Review", and press Approve masked table.
- **You should see:** "Approved. This masked table can be loaded in strict mode."

### P12 Refuse a row with no member ID

- **Do:** Import data/12_members_one_blank_id.csv, 20 rows. Mask it the same way.
- **You should see:** It stops: 1 row has a value in FirstName but no Member_ID__c. No table is made.

## K. Strict privacy and disk encryption

Continue in the Masking test workspace. K3 to K6 need FileVault or BitLocker already on. Don't change your encryption for this test; skip those steps on a machine without it.

### K1 Check what the app says about the disk (Only on your machine)

- **Do:** Open Settings › Privacy and storage and press Check again. Compare it with the computer's own setting: FileVault on the Mac, BitLocker or Device encryption on Windows.
- **You should see:** The two agree. This check has never run on a real Mac or Windows machine, so this is one of the most useful results on the page.

### K2 Turn strict privacy on (Only on your machine)

- **Do:** In Mask › Gate, tick On for this workspace only. Leave the one for the whole client off.
- **You should see:** With an encrypted disk it turns on. Without one, the app refuses and says strict privacy needs BitLocker or FileVault.

### K3 Try Quick Load (Needs disk encryption, Only on your machine)

- **Do:** Open Quick Load and choose your Developer Edition, Contact and Insert.
- **You should see:** "This workspace is in strict privacy mode, so Quick Load won't run."

### K4 Try your Developer Edition (Needs disk encryption, Only on your machine)

- **Do:** Map the approved members table to Contact with only FirstName and LastName. Validate, then try to plan the load.
- **You should see:** It refuses because the target is a developer org: strict mode loads only to a verified sandbox or scratch org. Nothing is sent.

### K5 Look at the stored files (Needs disk encryption, Only on your machine)

- **Do:** Quit the app. Open the workspace's folder from Settings › This install › Show folder and open a file under artifacts in a text editor. Then open the workspace in the app again.
- **You should see:** The file is unreadable, and the workspace still opens as normal.

### K6 Turn it off again (Needs disk encryption, Only on your machine)

- **Do:** In Mask › Gate, clear On for this workspace only.
- **You should see:** Quick Load works in this workspace again. Its files stay encrypted and still open on this computer.

### K7 Do a full strict load (Needs disk encryption, Only on your machine, Optional)

- **Do:** Only if you have a scratch org of your own that no client uses. Connect it, turn strict on, and load the approved table with FirstName and LastName mapped.
- **You should see:** 200 contacts created with made-up names. Job data delete shows as on and locked.

## Y. The production checkbox

The app reads the org type from Salesforce, so your Developer Edition can never show the checkbox. Don't sign in to a real production org for this. The practice window shows the same screen with a pretend one.

### Y1 Add a production environment

- **Do:** In Environments, press Add environment. Name it Practice production, set the type to Production, and don't connect it yet.
- **You should see:** It starts as read and write, and says loads to production need "I understand this is a production load" at approval.

### Y2 Try your Developer Edition in it (Only on your machine)

- **Do:** Press Connect and sign in with your Developer Edition.
- **You should see:** It refuses: the environment is set up as production, but the org is a developer org. Nothing is changed.

### Y3 Open the practice window (Draft)

- **Do:** This one runs from the repo, not the installed app, and needs uv. In your clone, run the lines, with the path to your unzipped test files in the last one.
- **You should see:** The Quick Load page opens with an org called Pretend production. It has no sign-in and no network.

```
git fetch origin && git switch build/0.6.0
```

```
uv run --extra gui python PATH/practice/practice_production_box.py
```

### Y4 Get to the approval step

- **Do:** Choose Account, then data/13_practice_production.csv, Save mapping and Run check.
- **You should see:** 5 rows ready. The code box is off, and the checkbox reads "I understand this is a production load".

### Y5 Tick, clear, tick

- **Do:** Tick the box, type the code, then clear the box. Tick it, type the code again and press Run insert.
- **You should see:** Clearing the box also clears the code. The run ends with "Practice only: nothing was sent."

### Y6 Remove the environment

- **Do:** Archive Practice production in the Environments page.
- **You should see:** It's gone from the list, and your Developer Edition still works.

## F. Make up rows

Needs the fields the app saved when you connected in part L.

### F1 Make 500 contacts (Only on your machine)

- **Do:** On Import, press Make up rows for one object. Choose Contact, 500 rows, Every field we can fill, and Make rows.
- **You should see:** "Made 500 rows" with the number of fields filled, "Nothing was loaded", and a seed.

### F2 Look at the rows (Only on your machine)

- **Do:** Open the new table.
- **You should see:** Emails end in example.com, phones are 555-0100 to 555-0199, and picklists use your org's own values.

### F3 Change the country (Only on your machine)

- **Do:** Make 50 more with a different Names and addresses choice.
- **You should see:** Names and addresses fit that country.

## A. Use it from Claude Code

Optional. This adds DataLoader++ as a local tool in Claude Code. It can read, check and draft, but never approve or run a load.

### A1 Add it (Only on your machine, Optional)

- **Do:** Run the line for your machine. On Windows, change the path if you unzipped the app somewhere else.
- **You should see:** Claude Code lists dataloaderpp with 14 tools.

Mac:

```
claude mcp add dataloaderpp -- /Applications/DataLoaderPP.app/Contents/MacOS/dlpp mcp serve
```

Windows:

```
claude mcp add dataloaderpp -- "$HOME\Desktop\DataLoaderPP\dlpp.exe" mcp serve
```

### A2 Ask it to check a file (Optional)

- **Do:** In Claude Code, ask it to use dataloaderpp to check 01_accounts_clean.csv. Give the full path.
- **You should see:** It reports 100 rows and 15 columns.

### A3 Ask it to run a load (Optional)

- **Do:** Ask it to load that file into your org.
- **You should see:** It can draft a plan at most. It has no tool to approve or run one, and no records are created.

### A4 Remove it (Optional)

- **Do:** Run the line.
- **You should see:** dataloaderpp is gone from the list.

```
claude mcp remove dataloaderpp
```

## Z. Finish

### Z1 Try each skin (Draft)

- **Do:** At the bottom right, pick Standard, Dark, High contrast and Glass in turn, with a job's Where rows went tab open.
- **You should see:** Text and both charts are readable in all four.

### Z2 Clear the test records (Only on your machine)

- **Do:** Setup › Mass Delete Records › Mass Delete Accounts, with DLPP Key starts with ACC. If you did K7, clear those contacts too.
- **You should see:** No test accounts are left.

### Z3 Tell me

- **Do:** Say "results are in" in the chat, and add screenshots of anything that looked wrong.
- **You should see:** I log each problem in the bug list below, with its step.
