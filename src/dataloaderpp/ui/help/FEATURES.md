# Features

What DataLoader++ does today, and whether you reach it from the desktop app, the `dlpp` command line or both. Everything here is built and covered by automated tests. What is not built yet is in [Roadmap](ROADMAP.md) and the README's current limitations.

## Clients, environments and sign-in

| Feature | App | CLI |
|---|---|---|
| Registry of clients, org families and environments (production, sandboxes) | Environment Manager | `dlpp client`, `dlpp env` |
| Workspaces kept apart per client, or Unassigned | Home | `dlpp workspace` |
| Sign in through the Salesforce CLI (`sf`) | Yes | `dlpp login --method sf-cli` |
| Browser sign-in (OAuth PKCE) with an External Client App | Yes | `dlpp login --method pkce` |
| Org ID and user confirmed at every connect, switch and rebind | Yes | `dlpp login`, `dlpp verify` |
| Production loads need "I understand this is a production load" ticked | Yes | Yes |

There is no username and password sign-in. How tokens are kept is in [Security and privacy](SECURITY_AND_PRIVACY.md).

## Import

| Feature | App | CLI |
|---|---|---|
| CSV with delimiter guessing; UTF-8 (default), UTF-16, cp1252 and Latin-1 | Yes | `dlpp import --encoding` |
| Excel `.xlsx`, one sheet at a time | Yes | `dlpp sheets`, `dlpp import --sheet` |
| Parquet | Yes | `dlpp import` |
| Made-up rows for one object, from the schema saved for an environment | Yes (Make up rows) | `dlpp fake` |

In the app, a CSV is read as UTF-8. When it isn't UTF-8, the app asks which encoding it was saved in, shows the first lines as each choice reads them, and imports with the one you pick. Files saved as CSV by Excel on Windows are often Windows (cp1252).

In the app, a file is read in the background. A bar above the page names the file, and the rest of the window keeps working. Cancel stops the import before anything is saved; on Replace this file, the old table stays.

Multi-character delimiters and old `.xls` workbooks are not supported.

With no file yet, Make up rows on the Import page makes rows for one object from the fields saved for the environment picked in the tree. Before any row is made, it shows how many fields it fills, which it leaves out and why, and whether a required field can't be filled (a load would fail on it). The rows are stored as a new table, like an imported file; nothing is sent to Salesforce and nothing is loaded. The people aren't real.

## Explore and prepare

| Feature | App | CLI |
|---|---|---|
| Column profile: nulls, blanks, distinct and repeated values, lengths, number and date summaries, top values, flags | Profile | `dlpp profile` |
| Data Explorer: a fast grid for large tables, with filter and sort | Data | – |
| Prepare with a live before-and-after preview, undo and redo | Prepare | – |
| Recipes: run the same steps again, export and import them | Prepare | `dlpp recipe run`, `dlpp validate` |
| Recipe runs stream with a memory guard | Yes | Yes |
| Compare two tables row by row | – | `dlpp diff` |
| Export to CSV or Parquet with a manifest | Yes | `dlpp export` |

Recipe steps: trim, collapse whitespace, change case, replace, regex replace, split, concatenate, rename, reorder, exclude, derive a copy, cast, blank to null, fill nulls, set columns to null, filter rows, parse dates, parse date-times, convert time zones, parse decimals, map values, exact de-duplication with survivor rules, and leave out of the load. A step that can't convert a value can block the run, set the row aside, or skip it.

## Org metadata and queries

| Feature | App | CLI |
|---|---|---|
| Local cache of the org's objects and fields, per environment | Yes | `dlpp schema pull` |
| SOQL workbench, with Bulk API 2.0 for large results; keep a result as a table | Query | – |
| API budget check against the org's limits | Quick Load, Advisor | `dlpp budget` |

## Mapping

| Feature | App | CLI |
|---|---|---|
| Map columns to fields by drag and drop, with saved versions | Map | – |
| Import a Data Loader `.sdl` file or an Excel mapping sheet | Map | `dlpp mapping import` |
| Check a mapping against the org's fields | Map | `dlpp mapping check` |
| Export a saved mapping, or open one from another workspace | Map | `dlpp mapping export` |
| Translation tables to carry record IDs between orgs | – | `dlpp xref build` |
| Match owners by email, username or federation ID, with a default owner | Map (Check owners), Validate | uses what Map saved |

## Validation

| Feature | App | CLI |
|---|---|---|
| Required fields, data types, picklist values by record type, dates, lookups against records in the org | Validate | `dlpp plan create` runs the same checks |
| State and country picklists: codes sent to a name field, names the org doesn't list, and a state code without a country code | Validate | `dlpp plan create` runs the same checks |
| Fix in Prepare, set rows aside, export issue rows or clean rows | Validate | – |
| Download a load-ready CSV for Data Loader or another tool: the rows our load would send, with a manifest of the rows left out | Validate | `dlpp export --load-ready` |

These checks run locally against the cached schema and, for lookups, a query of the org. They are not a Salesforce dry run.

When an org has state and country picklists on, fields like BillingState and BillingCountry take only the full names the org lists, and two-letter codes go in BillingStateCode and BillingCountryCode. A state code also needs the country code in the same row. Auto-suggest maps a column of codes to the Code field, and Validate blocks rows that would be refused.

## Plans, approval and loading

| Feature | App | CLI |
|---|---|---|
| Frozen, hashed plan of one load | Quick Load, Load | `dlpp plan create` |
| Approval by typing the plan's phrase | Quick Load, Load | `dlpp plan approve` |
| Insert, update and upsert | Quick Load, Load | `dlpp run` |
| REST Collections for up to and including 2,000 records, Bulk API 2.0 above | Yes | Yes, or `--api` to choose |
| Final checks right before the first request | Yes | Yes |
| Quick Load: file to approved plan in one guided flow | Quick Load | – |
| Plan this load: Validate's clean rows and mapping version to an approved plan | Load | – |

In the app there are two ways to send rows. Quick Load takes one simple file through its own guided flow. For a table you mapped and validated, Validate's Continue to Load (on once no row is blocked) keeps the clean rows as a new table and opens Plan this load on the Load page, with the mapping version the checks ran against pinned to the plan (INT-088). Check and plan runs Quick Load's own check, read-only; you type the code it shows, and Run, bottom right where Continue sits on the other steps, sends the load through the same runner as `dlpp run`. Rows set aside in Validate are not sent and stay listed in the kept table's manifest, and nothing is sent before the typed approval.

## Jobs, results and retry

| Feature | App | CLI |
|---|---|---|
| Job journal that survives a crash or a closed window | Jobs | `dlpp job list`, `dlpp job show` |
| A load too big for one Bulk job sent as parts, one Bulk job each, under one approval | Jobs (parts listed) | `dlpp job show`, `dlpp plan show` |
| Cancel a running Bulk API 2.0 job | Jobs | – |
| Results matched back to source rows by key | Jobs | – |
| Errors grouped by field and cause | Jobs | `dlpp job errors` |
| Retry table of the rows certainly not in Salesforce | Jobs | `dlpp job retry` |
| See where every input row went, stage by stage (import, prepare, validate, load), with the reason each group left; rows no record explains are shown as unexplained | Jobs (Where rows went tab) | `dlpp trace` |
| A Bulk job that stopped before uploading any rows is marked not sent when you reopen, so Retry sends them again after your approval | Jobs | `dlpp job resume` |
| Keep watching a Bulk job left at Salesforce when DataLoader++ closed, by hand or on reopen (off unless you turn it on in Settings) | Jobs | `dlpp job resume` |
| See a failed row's values locally, after you confirm | Jobs | – |
| Save the successes (with new record IDs) or the failures (with what was sent and the error) as CSV or Excel | Jobs | `dlpp job export` |

A retry table goes through a new plan and a new approval. Logs never hold record values. A saved successes or failures file holds record values and goes only where you save it.

## Load Advisor

| Feature | App | CLI |
|---|---|---|
| Object order, parent links, which API, API cost, what wasn't checked | Advisor | `dlpp advise` |
| Review a finished job's failures: groups by error code and field, row numbers, a suggested fix per group, a retry table of one group | Advisor (Review in Advisor on the Load page) | `dlpp advise failures` |
| Warn about past failures when planning the same object (off unless you turn it on in Settings) | Advisor | – |

The advisor is rule-based and works offline. It only reads and recommends. The failure review is optional and opens only when you press Review in Advisor; it shows error codes, field names, counts and row numbers, never record values or Salesforce's message.

## Privacy: the Mask step

Mask is step 4 of 7, between Prepare and Map. It is optional unless strict privacy is on for the client or the workspace. These parts are built on the `build/0.6.0` branch and ship in 0.6.0, the first tagged release, which is not tagged yet.

| Feature | App | CLI |
|---|---|---|
| Scan every value of a table for personal data, health conditions and diagnoses included; shows redacted shapes only (every digit as 9, every letter as A or a) | Mask, Fields | `dlpp privacy scan` |
| One masking rules file per client, versioned on every change; pick a classification and strategy per field and save it to the file | Mask, Fields and Policy | `dlpp privacy coverage` |
| Starter policies (General CRM, Healthcare, Financial services, Insurance, Public sector), each a draft that stays off until reviewed | Mask, Policy | `dlpp privacy starter list`, `dlpp privacy starter copy` |
| Mask into a new table with made-up values that stay the same for the same person; approved test fixtures for IDs such as SSNs. If masking can't finish, no table is made | Mask, Fields | `dlpp privacy mask` |
| Masking key in the system keychain, with rotation to a new namespace | Mask, Policy | `dlpp privacy key create` |
| Privacy gate: nine checks on the masked table, then approval by a named reviewer | Mask, Gate | `dlpp privacy gate`, `dlpp privacy approve`, `dlpp privacy status` |
| Strict privacy for a client or one workspace: a load needs an approved masked table, production and Developer Edition orgs are refused, Quick Load is off | Mask, Gate | `dlpp privacy strict` |
| Encryption at rest for strict workspaces: the disk must have BitLocker or FileVault on, stored files are encrypted with a key in the system keychain, and plain copies exist only while the workspace is open. If the key is lost, the stored files can't be opened | Mask, Gate | `dlpp privacy strict` |

Nothing on the Mask page is sent to Salesforce.

## Desktop app

- Four skins: Standard, Dark, High contrast and Glass.
- Settings page for preferences, Lucide icons and the bundled Inter font.
- Every page is usable at 1,280 by 800 and up.
- Each step page ends with one Continue button in the same place, bottom right, naming the next step: Import to Profile, Profile to Prepare, Prepare to Map (with the prepared table picked), Map to Validate and Validate to Load. It stays off until the step is done, with the reason beside it. Every step still opens from the rail or the step strip, and a step opened before the work it needs says what is missing, with a button to that step.
- Each step has one name and one icon everywhere: on the rail, in the step strip above every step page, on the page and on the Continue button that opens it. The strip shows each step's number and icon, a check on done steps, and a "here" mark on the page that is open. Each step's tooltip reads the same everywhere, such as "Step 3 of 7: Prepare. Clean the rows with a recipe you can run again."
- Keyboard shortcuts on every screen (Cmd in place of Ctrl on a Mac), each named in its button's tooltip:

  | Where | Keys |
  |---|---|
  | Anywhere | Ctrl+0 Home, Ctrl+1 to Ctrl+7 the seven steps, Ctrl+] and Ctrl+[ next and previous step, Ctrl+, Settings, Ctrl+N new workspace, Ctrl+I quick import, F1 or Ctrl+/ the list of keys, Ctrl+Q quit |
  | Home | Double-click a workspace or press Enter to open it; drop a CSV, XLSX or Parquet file on the window to import it |
  | Import | Ctrl+F add a filter, Esc clear filters, Ctrl+PgDown and Ctrl+PgUp next and previous page |
  | Prepare | Ctrl+Z undo, Ctrl+Shift+Z redo, Ctrl+Enter apply, Esc cancel, Ctrl+S save the recipe |
  | Mask | Ctrl+Enter scan the table |
  | Map | Ctrl+S save, Enter on a source row keeps the suggestion |
  | Validate | F5 run the checks again |
  | Load | Enter or double-click on a job shows its errors, F5 refresh |
  | Query | Ctrl+Enter run, Esc cancel, Ctrl+C copy the selected result rows |
  | Advisor | Ctrl+Enter ask |

  No key sends rows or approves a plan.
- The DataLoader++ icon on the window, in the Dock or taskbar, in Cmd-Tab or Alt-Tab, in the header and in About; the packaged app is named DataLoader++.
- A Help menu on the Help button at the top right, and in the menu bar on a Mac: Keyboard shortcuts lists every key above; User guide opens this page, Getting started, the CLI guide and Security and privacy inside the app, with no network needed; Report a problem opens the project's GitHub issues page in your browser, and only when you click it; About shows the version, Python, Qt, your operating system, the Apache 2.0 license and the notices for the libraries, font and icons that ship with the app.

## Command line

- Every command prints text or, with `--json` before the command, one JSON document.
- Exit codes are stable: see the [CLI guide](CLI_GUIDE.md).
- Arguments that look like secrets are refused before anything runs.
- `dlpp fake` makes up rows for one object from the schema saved for an environment (unique `@example.com` emails, 555-01xx phones, ZIP codes that match the state, picklist values the schema allows, a seed to make the same rows again) and stores them as a table to map and validate; it sends nothing and loads nothing. Parent and child records come later (0.8.0).
- `dlpp mcp serve` runs DataLoader++ as an MCP server on stdio, so a coding agent or assistant can list workspaces, profile tables, check files and mappings, trace where rows went, read jobs and plans, get advice and draft a plan. Its tools answer with the same JSON as the commands and never approve or run a load: that stays with a person at a terminal.
