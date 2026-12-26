# CLI guide

`dlpp` is the command line for DataLoader++. It covers most of what the desktop app does, for scripted and repeatable work, and runs on Windows, macOS and Linux. Install it as in [Getting started](GETTING_STARTED.md); from the repository folder, run it as `uv run dlpp`.

`dlpp` on its own prints the version and the first few commands. `dlpp --help` lists every command, and `dlpp <command> --help` explains one.

## Output and exit codes

Each command prints text by default. Put `--json` before the command (`dlpp --json import ...`) to get one JSON document: `{"ok": true, "exit_code": 0, "result": {...}}`, or `ok: false` with an `error` code and a `message`. The default can also come from the `DLPP_CLI_OUTPUT` variable or `preferences.toml`.

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | It ran and found problems |
| 2 | Usage error: an unknown option or a bad argument |
| 3 | Refused: a precondition failed and nothing was changed |
| 4 | Internal error; the message shows no detail, see the log |
| 10 | Validation blocked the load, or left no row to write |
| 11 | The privacy gate blocked it: in a strict privacy workspace, only an approved masked table can be loaded or exported |
| 12 | The org or user is not the one expected |
| 13 | The API budget check blocked the load |
| 14 | The plan needs an approval |
| 20 | The job ended partly done |
| 21 | The job's outcome is unknown and needs reconciling |

Changing any code is a breaking change.

`dlpp` never takes a secret on the command line: an argument that looks like a token or password is refused before anything runs. A consumer key can be read from a file with `--consumer-key-file`.

## Scope options

Most commands work inside one workspace. They take `--workspace` (an ID or the exact name of an active workspace) and either `--client` (an ID or exact name) or `--unassigned` for workspaces that belong to no client.

The commands that read an org for a workspace, `query` and `xref build`, need the environment and the workspace to be the same client's. Another client's workspace, or an Unassigned one, is refused with exit code 3 before signing in; `dlpp workspace assign` gives an Unassigned workspace its client first.

## Commands

| Command | What it does |
|---|---|
| `client create`, `list`, `show`, `rename`, `archive` | The clients at the top of the registry |
| `env create`, `list`, `show`, `archive` | Org families and environments under a client; every environment is read-write unless you pass `--read-only` |
| `workspace create`, `list`, `show`, `archive`, `assign` | Workspaces of a client, or Unassigned |
| `login` | Sign in with `--method sf-cli` or `--method pkce`, confirm the org and user, and save a connection profile |
| `verify` | Sign in again with a saved profile and check the org and user |
| `import` | Import a CSV, one sheet of a workbook or a Parquet file as a table |
| `sheets` | List a workbook's sheets |
| `profile` | Profile a table and keep the profile |
| `validate` | Check a recipe, mapping or translation overrides file against its contract |
| `recipe run` | Run a recipe on a table, as a new table; `--dry-run` tries the first 1,000 rows |
| `diff` | Compare two tables row by row |
| `export` | Export a table to CSV or Parquet, with a manifest; `--load-ready` writes the CSV a load would send, ready rows only |
| `query` | Run one read-only SOQL SELECT against an environment and keep the rows as a table; `--bulk` runs it as a Bulk query job with no row cap, `--all` includes deleted and archived records, `--out` also writes a file |
| `schema pull` | Fetch the org's object list, or bring named objects' fields up to date |
| `mapping import` | Turn a Data Loader `.sdl` file or an Excel mapping sheet into a mapping file |
| `mapping check` | Check a mapping against the org's fields and a table's columns |
| `mapping export` | Write a saved mapping as a mapping file or a Data Loader `.sdl` file |
| `xref build` | Build the translation tables a table's reference columns need |
| `budget estimate` | Estimate a load's API cost and check it against the org's limits |
| `advise` | Offline advice on a load: order, parent links, API, cost, what wasn't checked |
| `advise failures` | Group an ended job's failed rows by error code and field, with row numbers and a suggested fix for each group |
| `plan create` | Check a load against the org and freeze its plan |
| `plan list`, `show` | The workspace's plans and their approvals |
| `plan approve` | Approve a plan by typing its short code at the terminal; for production it first asks you to type `yes` to "This is a production load" |
| `run` | Send an approved plan's rows to Salesforce, once |
| `job list`, `show` | Jobs with their state, counts, steps and result files |
| `job errors` | Group an ended job's failed rows by field and cause |
| `job retry` | Make a new table of the rows certainly not in Salesforce; nothing is sent |
| `job export` | Save an ended job's successes or failures as a CSV or Excel file |
| `trace` | Show where every input row went, stage by stage, for a table or (with `--job`) a job; rows no record explains are shown as unexplained |
| `fake` | Make up rows for one object from the schema saved on this computer and store them as a new table; nothing is sent to an org and nothing is loaded |
| `mcp serve` | Run DataLoader++ as an MCP server on stdio for a coding agent or assistant; its tools read, check, trace, advise and draft plans, and never approve or run a load |
| `job resume` | Settle a Bulk job DataLoader++ closed on: mark its rows not sent if none were uploaded, or watch it at Salesforce to its end |

`job resume` (INT-127, INT-132) sends nothing again. A Bulk job that stopped before Salesforce gave it a job number never uploaded a row, so every row is marked not sent and the job ends Failed (exit 1); `job retry` then makes them a new table. A job Salesforce has is watched over the plan target's saved sign-in, which never opens a browser: a job still open at Salesforce is aborted with its rows not sent, and one that finished has its results collected. It exits like `run` (0, 1, 20 or 21), 3 when the job is running in another window, went through REST Collections or is one part of a split load, and 12 when the saved sign-in is for another org.

For a Bulk job, `job errors`, `job retry`, `job export` and `job resume` need the target org's schema saved on this computer, which connecting to the environment once does. For a load sent as several Bulk jobs, name the plan's job; it covers every part.

`job export` saves one file for an ended job. `--kind successes` gives each input row with the record ID Salesforce made and whether the record was created. `--kind failures` gives each input row that failed or was never processed, with the columns that were sent, the error code and Salesforce's message, so you can fix the rows where the data came from. The format follows the file's suffix, or `--format csv|xlsx`; Excel is refused past 1,048,575 rows. An existing file is kept unless you add `--force`. The file holds record values, so the command prints only the row count:

```
dlpp job export JOB_ID --workspace "Accounts load" --client "Example Co" --kind failures --out failures.csv
Saved 20,000 failures to failures.csv (2 parts joined).
Record values are in the file only; none are printed.
```

`export --load-ready` checks a table against a saved mapping, the way Validate does, and writes the CSV our load would send: Salesforce field names as headers, the mapping and transforms applied, lookups by external key as `Account.DLPP_Key__c`, and `#N/A` where the mapping clears a field. Only rows that can load go in. The rows left out are listed, with their reasons, in a manifest beside the file (`accounts.load-ready.manifest.json` for `accounts.load-ready.csv`), with the object, operation, mapping version, counts and the file's sha256. It needs the org's schema saved on this computer and sends nothing. When every row is blocked it writes nothing and exits 10:

```
dlpp export TABLE_ID accounts.load-ready.csv --load-ready --mapping account-upsert --env Acme/Core/UAT --workspace Q4 --client Acme
Checked against mapping account-upsert version 1, Account upsert on Legacy_Key__c
Wrote 233 rows to accounts.load-ready.csv
Left out 7 row(s) that can't load, listed in accounts.load-ready.manifest.json
```

For Salesforce Data Loader, turn on Use Bulk API or Use Bulk API 2.0. With either, `#N/A` clears a field and an empty cell leaves it unchanged; Insert null values isn't used. Don't load the file with Bulk API off, because `#N/A` would be written as text. Lookup columns are in the Bulk API 2.0 header form; map them in Data Loader's mapping step. That form isn't confirmed with Data Loader yet.

`advise failures` reads an ended job's results and changes nothing. Add `--by-code` to group by error code only, and `--format json` for rule IDs, row numbers and shares. It prints codes, field names, counts and row numbers, never a value:

```
dlpp advise failures JOB_ID --workspace "Accounts load" --client "Example Co"
Contact insert: 3 failed rows in 2 groups
2       67%  REQUIRED_FIELD_MISSING   LastName       Mapping: map LastName              FIX-REQUIRED
1       33%  ALL_OR_NONE_OPERATION_R… -              Retry as is, after the others      FIX-ROLLBACK
Codes and field names only; no record value or Salesforce message is printed.
```

`query` names the environment with `--env`, as its ID or as CLIENT/FAMILY/ENVIRONMENT, such as `--env Acme/Core/UAT`. Without `--bulk` it reads up to 50,000 rows and refuses a bigger result, pointing at `--bulk`. With `--bulk` it refuses, before any job is created, a query that Bulk can't run, shows the job's progress on stderr, and stops the job at Salesforce if you press Ctrl+C:

```
dlpp query "SELECT Id, Name FROM Account" --bulk --env Acme/Core/UAT --workspace Q4 --client Acme --out accounts.csv
Bulk query 750SYNTH0000Q01AAA
done: 1,284,330 rows, 4 files
wrote accounts.csv
```

## Made-up rows for one object

`dlpp fake` makes up rows for one object from the schema saved on this computer for an environment, and stores them as a new table in the workspace. It reads no org and loads nothing: the table goes through Map, Validate and a plan like any imported file.

```
dlpp fake Contact ENV_ID --workspace "Test data" --client "Example Co" --rows 500 --seed 42
Made 500 rows for Contact in table 01J... (seed 42, en_US).
Filled 14 fields; left out 9: 3 not createable, 2 lookups, 1 formula, 3 optional.
Nothing was loaded. Map and validate the table like any import.
```

- It fills the fields a record needs (`--required-only`) or every field it can make a value for. Lookups, formulas, auto-numbers, fields you can't create and fields set by code are left out, and the output says why for each.
- Emails are unique and end in `@example.com`; phone numbers use 555-0100 to 555-0199; websites are on `www.example.com`. Each row is one made-up person with one address per address group; in en_US the ZIP code matches the state. With state and country picklists on, it fills the codes and leaves the State and Country text out.
- Picklist values come from the saved schema, and a dependent picklist takes a value its controlling field allows. Unique and external ID fields get unique values.
- `--seed` makes the same rows again with the same schema and app version; without it a seed is drawn and printed. `--locale` is one of en_US, en_GB, en_CA, en_AU, en_IN, de_DE, fr_FR, es_ES. `--rows` is 1 to 50,000.
- If a required field can't be filled (a required lookup, say), the table is still stored, the field is named and the command exits 1, because a load of that table would fail.
- The output names fields and counts, never a made-up value. The names and addresses come from the Faker library and are not real people.

## MCP server for coding agents

`dlpp mcp serve` runs DataLoader++ as an MCP server on stdin and stdout, for a coding agent or assistant that speaks the Model Context Protocol. The agent can list workspaces, profile a table, check files and mappings, trace where rows went, read jobs and plans, review a job's failures, get advice and draft a plan. No tool approves a plan, runs or retries a load, exports rows or runs a query: approving and running stay with a person at a terminal (`dlpp plan approve`, `dlpp run`).

Each tool answers with the same JSON document as the `dlpp --json` command it runs, so it holds counts, codes, field names and IDs, never a record value. Paths in tool arguments must be absolute.

To add it to an MCP client, point the client at the `dlpp` command:

```
{
  "mcpServers": {
    "dataloaderpp": { "command": "dlpp", "args": ["mcp", "serve"] }
  }
}
```

For Claude Code: `claude mcp add dataloaderpp -- dlpp mcp serve`.

## Every step from the command line

Each step of the app, and each tool beside the steps, has a way through `dlpp` or a file you write and check (CLI-15). Mappings, recipes and translation overrides are files checked with `dlpp validate --kind`; there is no editor on the command line.

| Step | In the app | From the command line |
|---|---|---|
| Clients and workspaces | Home, the client picker and New workspace | `dlpp client create`, `dlpp workspace create`, `dlpp workspace list` |
| Environments and sign-in | Environment Manager: add an environment, Connect, Reconnect | `dlpp env create`, `dlpp login`, `dlpp verify` |
| Import | Import a file into the workspace | `dlpp import`, `dlpp sheets` for a workbook |
| Profile | The column profile | `dlpp profile` |
| Prepare | Recipe steps | A recipe file, checked with `dlpp validate --kind recipe` and run with `dlpp recipe run` |
| Map | Map columns to fields, saved mappings | A mapping file from `dlpp mapping import` or written by hand, checked with `dlpp validate --kind mapping` and `dlpp mapping check`; `dlpp mapping export` writes a saved one |
| Mask | The Mask step: scan, coverage, masking, the privacy gate and approval; strict privacy for a client or workspace | `dlpp privacy scan`, `dlpp privacy coverage`, `dlpp privacy mask`, `dlpp privacy gate`, `dlpp privacy approve`, `dlpp privacy status`, `dlpp privacy strict`, `dlpp privacy key create`, `dlpp privacy starter list`, `dlpp privacy starter copy` |
| Validate | The checks against the org's fields | `dlpp mapping check`, then `dlpp plan create`, which runs the same checks and stops with exit code 10 when they block |
| Load | Plan this load, approve, run | `dlpp budget estimate`, `dlpp plan create`, `dlpp plan approve`, `dlpp run` |
| Jobs | The Jobs page: results, errors, retry, save results | `dlpp job list`, `dlpp job show`, `dlpp job errors`, `dlpp job retry`, `dlpp job export`, `dlpp trace --job` |
| Quick Load | The one-screen load | The same as Load: `dlpp plan create` and `dlpp run` |
| Query | The SOQL workbench | `dlpp query` |
| Advisor | Load Advisor and Review in Advisor | `dlpp advise`, `dlpp advise failures` |

## A load from the command line

```bash
dlpp client create "Example Co"
dlpp env create "Example Co" Main UAT --type sandbox
dlpp login "Example Co" Main UAT --method sf-cli --alias SF_ALIAS
dlpp workspace create "Accounts load" --client "Example Co"
dlpp import accounts.csv --workspace "Accounts load" --client "Example Co"
dlpp schema pull "Example Co" Main UAT --object Account
dlpp mapping import accounts.sdl --object Account --operation insert --out accounts-mapping.json
dlpp plan create "Example Co" Main UAT --table TABLE_ID --mapping accounts-mapping.json --workspace "Accounts load" --client "Example Co"
dlpp plan approve PLAN_ID --workspace "Accounts load" --client "Example Co"
dlpp run PLAN_ID --workspace "Accounts load" --client "Example Co"
dlpp job show JOB_ID --workspace "Accounts load" --client "Example Co"
```

Replace `SF_ALIAS` with your Salesforce CLI alias, and `TABLE_ID`, `PLAN_ID` and `JOB_ID` with the IDs that the earlier commands print.

For a Bulk job, `job show` also prints the retries and processing times Salesforce reports, with a hint when there were many retries or automation took most of the time. When Salesforce left a message about the job, it says so but doesn't print it, because the message can quote record values; open the job on the app's Jobs page to read it.

`plan create` refuses a load whose checks are blocked. If some results could not be checked, it asks for `--accept-unknown`. Approving is always a separate step that a person takes at the terminal.
