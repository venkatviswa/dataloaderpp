# Changelog

Release notes for DataLoader++. Each version lists Highlights first (what a user notices), then Upgrade notes (anything they must do), then Added, Changed, Fixed, Security and Known issues. Versions follow semantic versioning; the MVP track is 0.1.0 to 0.4.0 and the V1 track is 0.5.0 to 1.0.0. Add to Unreleased in the same commit as the change; at release, Unreleased becomes the version.

## Unreleased

### Highlights

- Repository starter: specification v0.6, architecture, test plan, threat model, support matrix, release checklist, ADR-0001 to ADR-0019 and the MVP build plan (INT-001 to INT-049).

### Upgrade notes

- None (no code yet).

### Added

- Repository skeleton (INT-001): the `dataloaderpp` package with its seven layers, `dlpp` and `dataloaderpp` commands that say the app is not built yet, and one gate script, `scripts/check.sh`, that runs every check and fails if any one fails.
- Safety checks from the first commit: import rules between layers, a model allowlist that refuses Chinese-origin models (Qwen, BGE, GTE and others), a no-client-names scan, a secret scan, no network in tests, and tests kept away from the real data and home folders.
- CI workflow running the full gate on Windows and macOS, and a job that proves the CLI runs without PySide6.
- Packaging spike (INT-002): proof on Windows and macOS that the stack installs on Python 3.14 and that one bundle holds the windowed app and a console `dlpp` that prints to a terminal. Findings in the INT-002 evidence; the app needs macOS 14 or later.
- Encryption spike (INT-004): measures what encrypting the workspace database and Parquet files costs on Windows, macOS and Linux, and runs the disk-encryption check on real Windows and Mac machines. Findings and a recommendation for DEC-04 are in the INT-004 evidence; DuckDB needs its `httpfs` extension to write encrypted files, and Polars cannot read encrypted Parquet.
- Core contracts and redacting logger (INT-005): typed models for datasets, artifacts, plans, jobs and approvals, with the plan hash and the job state rules; typed errors; JSON logs that keep out secrets, record values and exception text, proved by a canary test with planted values. Pydantic is the first runtime dependency.
- Command line (INT-008): `dlpp --version`, `--json` and `--text`, documented exit codes for scripts and CI (ADR-0020), and a refusal of any argument that looks like a secret, without echoing it. Typer is the CLI library.
- Preferences file (INT-008): `preferences.toml` with allowlisted settings only, written safely; a damaged file is set aside as a `.bak` copy and the defaults load, with a note. A setting comes from the command line first, then a `DLPP_*` variable, then the file, then the default; `DLPP_CLI_OUTPUT=json` makes JSON the default output.
- Client registry (INT-006): clients, org families and environments kept in `registry.sqlite` in the user data folder, with archive in place of delete, at most one active production per org family (read-only by default), and recents kept per client with Clear recents and Remember recents. The file never holds a secret or a record value. No commands use it yet; the CLI and the Environment Manager come later.
- Workspaces (INT-007): each workspace lives in its own folder under its client, named by a random ID so no path shows a client name, with only your account able to open it. Its own `state.sqlite` keeps the artifact list with checksums and never a record value; artifacts are written once and checked when read. One client can never list or open another's workspaces. You are warned when the disk is not confirmed encrypted, or when you choose a folder outside the default place, and a workspace can delete its files when it closes. Each workspace also gets one DuckDB database for its working tables, which can only read and write files inside that workspace (INT-007 part 2). Polars and DuckDB are now runtime dependencies.
- CSV import (INT-009): a CSV goes into a workspace as two artifacts that can't be changed: the original file and a parsed table, each value kept exactly as written (leading zeros, blanks, an empty string apart from a missing value). You choose the encoding (UTF-8, UTF-16, Latin-1), delimiter, quote and whether there is a header. A file with broken lines is refused with the line numbers and the reason, never the line itself; you can choose to skip those lines and keep the rest. Every row keeps its place in the file. The workspace records the file's checksum and the options used, never its name, column names or values.
- Transforms (INT-015): twenty cleaning operations on an imported table: trim, collapse spaces, change case, replace (plain or pattern), split, concatenate, rename, reorder, drop, copy, cast to text, whole number, decimal or true/false, blanks to empty, fill empty values, keep or drop rows, read dates and date-times in given formats, show date-times in another time zone, read decimals written with a comma, and map values. Each run makes a new table and keeps the old one. Values that cannot be converted stop the run by default, or go to a separate quarantine table with the reason, or are dropped and counted when you explicitly allow it. A date-time without an offset needs a named time zone; the computer's own zone is never assumed, and times that do not exist or happen twice at a daylight-saving change are flagged.
- Recipes (INT-016): a recipe is the list of cleaning steps kept as a JSON file in the workspace, which you can read, edit, keep under version control and run again on next month's file. You can add, remove, move and replace steps, with undo and redo. Running a recipe makes one new table and keeps the input as it was, plus a quarantine table for each step that set rows aside; if a step stops the run, it says which step and nothing is kept. A dry run tries the first 1,000 rows and keeps nothing. Recipes are checked strictly: only known steps and fields, no code, no file paths, at most 1 MiB. The recipe format is published as a JSON Schema in the package.
- Exact duplicates (INT-017): a new step removes identical copies of a row, either comparing whole rows or a business key such as an external ID. When rows share a key but hold different values, the run stops by default; you can instead set the whole group aside for review, or keep one row by a rule (first, last, newest or oldest by a date or number column, or the most filled-in) and set aside the rows that differ from it. A row that differs is never dropped quietly: it is kept or in the review table, marked with its group. Recipes can use the step as written in the spec.
- Export and whole-field handling (INT-019): a cleaned table can be saved as a CSV or Parquet file for Salesforce or another tool. CSV files use the date and time formats Salesforce reads, with times in UTC. Two new steps: one blanks every value in chosen columns, and one keeps chosen columns for matching but leaves them out of every export, however many steps come later. Each export writes a small manifest beside the file listing what was written and left out, and it says the data isn't masked yet. The app keeps a record of each export without the file's location or any values.
- Offline commands (INT-050): `dlpp import`, `dlpp profile`, `dlpp recipe run`, `dlpp validate`, `dlpp diff` and `dlpp export` run the whole offline flow from a terminal or a script, in text or JSON. `dlpp diff` compares two tables row by row and shows how many rows and cells changed, never the values. `dlpp validate` checks a recipe file before you use it and lists each problem by where it is. A test runs the same steps through the app's services and through the commands and gets identical files.
- Profiling (INT-011): each column of an imported table gets its row, null and blank counts, the type its text looks like, distinct and duplicate counts, lengths, number and date ranges, and flags for columns that look empty, constant, mixed-format or like an ID. Figures computed on a sample say so, with the sample size; row, null and blank counts are always exact. By default a profile holds no record values; most-common values appear only when you ask. Profiling 1M rows by 30 columns took 17 to 35 seconds and under 1.7 GB of memory on the Windows and Mac test machines.
- Setup commands (INT-047): `dlpp client`, `dlpp env` and `dlpp workspace` create, list, show, rename and archive clients, org families, environments and workspaces, in text or JSON, over the same services the app will use. Archive asks you to type the name back, or needs `--yes` in scripts, and never touches what sits under it. `dlpp workspace assign` gives a workspace that belongs to no client to one client; assigned workspaces never move. A test runs a two-client session and finds no name, ID or path in `preferences.toml`.
- XLSX import (INT-010): `dlpp import` takes `.xlsx` and `.xlsm` workbooks as well as CSV, one sheet at a time, chosen with `--sheet` or `--sheet-number` (the first visible sheet otherwise); `dlpp sheets FILE` lists a workbook's sheets. Every value is kept as text, a formula as the value Excel last saved, and macros never run. Old `.xls` files, password-protected workbooks and files that unpack too large are refused with a clear message.
- Delimiter guess and Parquet import (INT-051): `dlpp import` works out a CSV's delimiter from its first lines (comma, tab, semicolon, pipe, tilde or caret) and says which it used; `--delimiter` still sets it. Parquet files import directly, every value kept as text (true and false as TRUE and FALSE, date-times with a time zone in UTC); columns holding binary data or lists are refused, as are files that would unpack too large.
- GUI test harness (INT-048), for developers: pytest-qt tests in `tests/gui` drive real widgets with a fake network that only reads and the real services over a throwaway data folder, check every custom Qt model, check that every control has a name and can be reached with Tab, and compare screenshots against reviewed baselines. The CLI still installs and tests without the desktop libraries.
- Schema service (INT-024), for the connected release: reads an org's objects, fields, record types and dependent picklists through describe and the UI API (minimum API version 60.0) and keeps them in a cache folder inside the data folder, one folder per environment, org and API version, with file names that never show an object name. The cache can be deleted at any time. Fields whose access Salesforce does not report are shown as unknown and warned about, never treated as not allowed. Nothing calls Salesforce yet: sign-in comes with INT-021 and INT-022.
- Mapping files (INT-026): a JSON file says which column or fixed value fills each Salesforce field for an insert, update, upsert or delete. DataLoader++ can suggest a mapping from column names, field labels and your own aliases, never offering a field the operation cannot write, and can check a mapping against the object's fields: missing required fields, read-only fields, a missing record ID or upsert key, and columns left unmapped. Each problem is marked as blocked, unknown or a warning. `dlpp validate --kind mapping` checks a mapping file offline.
- Value checks before a load (INT-027): every mapped value is tested against its Salesforce field: required fields, record IDs and upsert keys (blank or repeated), text too long (never cut), numbers, dates, date-times with a time zone, checkboxes, picklist and multi-select values (per record type when known), dependent picklists and record types. Each problem row gets its row number, field and rule, with no values, and the rows that can go are written to a clean table. Values Salesforce would accept but change, like extra decimals or an unlisted value in an open picklist, are marked as warnings.
- Lookup checks (INT-028): every lookup value, such as a contact's account or a record's owner, is checked against the target org before a load, either as a record ID or as a parent's own key named in the mapping (for example Account.Legacy_Key__c). Each distinct value is asked for once, in small read-only batches. Rows whose parent is missing, or whose key matches more than one record, are blocked; DataLoader++ never guesses. The target IDs found are kept for the load.
- Mapping import (INT-029): `dlpp mapping import` turns a Salesforce Data Loader `.sdl` mapping file, or an Excel mapping sheet in the documented template (or your own headers, named once in a small header file), into a DataLoader++ mapping file. Constants, one constant for several fields, escaped spaces and export files all work. A line or row it cannot read is left out and listed by its line number, never guessed, and an existing file is never overwritten.
- Plans and approvals (INT-033), the safety core for the loader: a plan freezes the table, the mapping, the load settings, the translation table version and the target connection into one hash. You approve it by typing the first 8 characters of that hash (for production, the environment's name first), and the approval covers that plan only: if anything changes afterwards, or the environment is archived or set to read-only, the run refuses and asks for a new plan. Production is read-only unless you set it to read-write. Plans and approvals are kept in the workspace and never edited or deleted. The `dlpp plan` and `dlpp run` commands follow in INT-045.
- Load settings and request building (INT-034): the choices about how values are written are now part of every plan, so approving a plan approves them too. Assignment rules are off and always sent as off unless you choose otherwise; the duplicate-rule header is sent only when you ask; a blank leaves a field alone unless insert nulls is on and the mapping marks that field to clear. Times without a zone are read in the source time zone you set, and a local time that happens twice or never because of daylight saving is flagged in preflight rather than guessed; day-first or month-first dates are read when you choose that order. The loader builds the exact Collections JSON and Bulk 2.0 CSV it will send, split into requests and jobs within Salesforce's limits, and refuses anything it would have to cut or guess. Sending starts in INT-036.
- Documentation set and coding standards (profiles A and D).
- ain-kit 0.2.0 guardrails: intent template with Out of scope, Constraints, Open questions, Files that change and Departures; `docs/REVIEW.md`; `scripts/ain/` scope check, secret scanner and the Salesforce write guard, wired as a Claude Code hook in `.claude/settings.json`.

### Changed

- `dlpp import` guesses a CSV's delimiter by default (INT-051); before, it assumed a comma unless `--delimiter` was given. Comma files import as before.

### Fixed

- Nothing yet.

### Security

- Rules that every release must keep are listed in AGENTS.md "This repository" and docs/THREAT_MODEL.md.

### Known issues

- See BUILD_PLAN.md "Known issues".

<!--
Template for a release:

## X.Y.Z (YYYY-MM-DD)

### Highlights
### Upgrade notes
### Added
### Changed
### Fixed
### Security
### Known issues
-->
