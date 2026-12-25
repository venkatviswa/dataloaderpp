# Roadmap

What comes after the loader-first MVP. Releases are capability gates in build order, not dates. The detailed plan is in [BUILD_PLAN.md](../BUILD_PLAN.md) and [SPEC section 18](SPEC.md#18-delivery-roadmap).

## MVP (0.1.0 to 0.4.0): built, being finished

Foundation, offline studio, connected read and the loader are built. A first live insert of 100 made-up Accounts into a Developer Edition org has worked. Before the first release tag: the full live end-to-end run on that org with made-up data, packaged Windows and macOS builds, and a hand test of the whole app.

## V1

| Release | What it adds |
|---|---|
| 0.5.0 Traceability, MCP and test data | A chart that shows how many rows dropped out at each step (Prepare, Validate, Load) and why, an MCP server so an AI assistant can profile, check and plan a load while you keep the approval, and made-up test rows for one object built from its Salesforce fields |
| 0.6.0 Privacy studio | Find personal data, masking policies, made-up stand-in values that stay consistent, a privacy gate before export or load, and encryption of the data folder |
| 0.7.0 Loader completion | Soft delete, more sign-in methods (JWT for unattended runs), more REST APIs, audit fields and serial processing, joins, Quick Load templates, and a read-only SQL console over your tables |
| 0.8.0 Sandbox seeding | Sample a set of parent and child records, or make up parent and child test records, and load them into a sandbox in the right order |
| 0.9.0 More APIs | A Bulk API 1.0 serial option if tests show it is needed, and a GraphQL explorer |
| 1.0.0 Public V1 | Signed Windows installer and notarized macOS app, a software bill of materials, a docs pass, published benchmarks, and a usability and security review |

## Also planned, not yet scheduled

- Reopen and keep watching a Bulk job after the app was closed.
- A Check for updates button.
- An Impact card in the Load Advisor: a read-only list of the rules, flows, triggers and duplicate rules a load would touch.
- Read-only source connectors: SharePoint and OneDrive first, then Google Drive, then SFTP.

## Later (V1.x and V2)

Masking inside a sandbox, follow-up questions to the Load Advisor answered from its findings only, notebook export, and more Salesforce APIs. Each needs its own review before it is planned.

Ideas that aren't planned yet are parked in [the backlog](intents/BACKLOG.md).
