# Roadmap

Where DataLoader++ stands and what comes next. Releases are capability gates in build order, not dates. The detailed plan is in [BUILD_PLAN.md](../BUILD_PLAN.md) and [SPEC section 18](SPEC.md#18-delivery-roadmap); what changed is in the [changelog](../CHANGELOG.md).

No version has been tagged yet. 0.6.0 will be the first tag (decided December 26, 2026): it holds everything built for 0.1.0 to 0.6.0, so there is no 0.4.0 or 0.5.0 release.

## Where things stand (December 26, 2026)

"Built" means the code is written and its automated tests pass. "Tested by hand" means a person ran it in the app against a real org with made-up data. The two are kept apart on purpose: automated tests use a stand-in for Salesforce.

| Milestone | Built | Tested by hand |
|---|---|---|
| MVP: 0.1.0 Foundation, 0.2.0 Offline studio, 0.3.0 Connected read, 0.4.0 Loader | Yes. Checks green on Linux, Windows and macOS. | Partly, on December 17, 2026, against a sandbox: the six steps on an Accounts file, an upsert, four more files, Quick Load and Query ([results](delivery/hand-tests-2026-12-17.md)). One live insert of 100 made-up Accounts into a Developer Edition org has worked. |
| Built for 0.5.0: Where rows went, the MCP server, made-up rows for one object, lost Bulk jobs | Yes. Checks green on Linux, Windows and macOS. | Not yet. |
| 0.6.0 Privacy studio: detection, masking rules and keys, masking, the privacy gate, strict privacy, encryption of strict workspaces, `dlpp privacy`, starter policies, deleting job data at Salesforce | Yes. Checks green on Linux, Windows and macOS at the last push; fixes made since pass the full local check and are waiting for a CI run. | Not yet. |
| Also in 0.6.0: production loads approved with a ticked acknowledgement, Download load-ready CSV, strict workspaces export only an approved masked table, Waterfall and Reasons views | Yes. They pass the full local check and are waiting for a CI run. | Not yet. |

The unsigned Windows and macOS preview builds have been made by GitHub's runners, but nobody has run them by hand yet, and the full live end-to-end run on a Developer Edition org is still to come.

## Left before the 0.6.0 tag

- **The hand test:** the 0.6.0 [run sheet](delivery/run-sheet-0.6.0.md), with the made-up test files, on Windows and macOS preview builds and a Developer Edition org.
- **The packaged smoke and the live end-to-end run** (INT-049 and INT-046), now part of that run sheet.
- **A CI run** on the commits made since the last push to `build/0.6.0`; that push also makes the 0.6.0 preview builds.
- **Bugs** the hand test finds.
- **Decisions** listed below that need an answer before the tag.

## After 0.6.0

| Release | What it adds |
|---|---|
| 0.7.0 Loader completion | Soft delete; JWT sign-in for unattended runs, and a look at device flow and client credentials; REST Rows and Composite; Set Audit Fields and serial processing; joins; Quick Load templates; a read-only SQL console over your tables, if its safety spike passes. Load Advisor gains an Impact card (the validation rules, flows, triggers and duplicate rules a load would touch) and "before you load" tips from object names and the saved schema. Also lock-friendly Bulk ordering with a record-size check, loading files and attachments (after a decision record that changes the V1 attachments rule), and downloading Bulk query pages in parallel. |
| 0.8.0 Sandbox seeding | Sample a set of parent and child records, or make up parent and child test records, and load them into a sandbox in the right order |
| 0.9.0 More APIs | A Bulk API 1.0 serial option if tests show it is needed, a GraphQL explorer, and possibly sObject Tree |
| 1.0.0 Public V1 | Signed Windows installer and notarized macOS app, a software bill of materials, a docs pass, published benchmarks, and a usability and security review |

## Also planned, not yet scheduled

- A Check for updates button.
- Importing several files at once.
- Read-only source connectors: SharePoint and OneDrive first, then Google Drive, then SFTP.
- After the first tag: repeated keys on an insert, checking a file against records already in the org, near-match duplicates with a person's approval, and "keep one row, skip the rest" for a repeated key.
- Profile charts (histograms and missing-value bars).

## Open decisions

- Whether the privacy scan should flag health and diagnosis columns, and in which release. Today it has no such category, so outside a strict workspace those columns can be exported or loaded with no warning. Strict workspaces are not affected, because only an approved masked table leaves them.
- Disconnect versus delete for a saved sign-in: today Disconnect revokes the sign-in at Salesforce and removes it from the keychain, and there is no separate Delete.
- Unattended CI writes (DEC-06) and device flow and client credentials (DEC-15), both for 0.7.0.
- Whether to buy a code-signing certificate and an Apple Developer membership, before 1.0.0.
- Counsel review of redistributing Qt under the LGPL, before the first public release.
- A backup file for a strict workspace's key: left out for now, so a lost keychain entry means that workspace's stored files can't be opened.

## Later (V1.x and V2)

Masking inside a sandbox, follow-up questions to the Load Advisor answered from its findings only, notebook export, and more Salesforce APIs. Each needs its own review before it is planned.

Ideas that aren't planned yet are parked in [the backlog](intents/BACKLOG.md).
