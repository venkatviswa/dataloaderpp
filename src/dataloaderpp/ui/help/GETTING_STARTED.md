# Getting started

This guide installs DataLoader++ from source and walks through a five-minute offline example. No Salesforce org is needed for the example. The commands and numbers here are checked by `tests/unit/test_examples_tutorial.py`, so they stay true as the code changes.

## Install

You need Python 3.14 and [uv](https://docs.astral.sh/uv/). The desktop app runs on Windows 11 x64 and macOS on Apple Silicon; the `dlpp` command line also runs on Linux.

```bash
git clone https://github.com/venkatviswa/dataloaderpp.git
cd dataloaderpp
git checkout build/0.1.0-foundation
uv sync --frozen --extra gui
```

`--extra gui` installs PySide6 for the desktop app. Leave it out if you only want the command line.

Check it works:

```bash
uv run dlpp                 # the version and the first commands
uv run dataloaderpp-gui     # the desktop app
```

In the commands below, `dlpp` means `uv run dlpp` from the repository folder.

## A five-minute offline example

`examples/accounts.csv` is a made-up accounts file, 42 rows by 7 columns. Every company name is invented and every phone number uses the 555-01xx range kept for fiction. It has the problems a real export usually has:

- State names written five ways (`VA`, `va`, `Virginia`, `north carolina`, blanks).
- Dates in three formats (`2016-07-14`, `9/4/2016`, `08.02.2024`), two impossible dates (`2024-02-30`) and one `not known`.
- Names with spaces around them.
- Two rows repeated exactly.
- Blank industries, employee counts and one blank phone.

### 1. Make a workspace

```bash
dlpp workspace create demo --unassigned
```

A workspace holds one piece of work: its imported files, tables, recipes, mappings and jobs. `--unassigned` puts it outside any client; for client work you would first run `dlpp client create`.

### 2. Import the file

```bash
dlpp import examples/accounts.csv --workspace demo --unassigned
```

It reports 42 rows and 7 columns, the delimiter it guessed (comma) and a table ID that starts with `art_`. Keep that ID: in the next steps, replace `TABLE_ID` with it. Add `--json` before the command (`dlpp --json import ...`) to get the same answer as JSON.

### 3. Profile it

```bash
dlpp profile TABLE_ID --workspace demo --unassigned
```

The profile shows 2 repeated rows, 8 different spellings in BillingState, blanks in Industry and Employees, and that only about half of Customer_Since reads as a date.

### 4. Check and run the recipe

`examples/tidy-accounts.recipe.json` is a recipe: six steps that trim names, drop exact repeats, put Industry in title case, map state names to codes, read the three date formats and cast Employees to a whole number. Rows whose date can't be read are set aside rather than failing the run.

```bash
dlpp validate examples/tidy-accounts.recipe.json
dlpp recipe run examples/tidy-accounts.recipe.json TABLE_ID --workspace demo --unassigned
```

The run reports 42 rows in, 37 out, step by step: 2 repeated rows dropped and 3 rows set aside by the date step. The set-aside rows are kept in the workspace as their own table, so nothing is lost. The cleaned rows are a new table, with its own `art_...` ID; the original is never changed.

In the desktop app you can open the same table in Prepare, add these steps one by one with a live before-and-after preview, and export the recipe to a file.

### 5. Export the result

Replace `CLEAN_TABLE_ID` with the ID of the cleaned table that the recipe run printed.

```bash
dlpp export CLEAN_TABLE_ID accounts-clean.csv --workspace demo --unassigned
```

This writes 37 rows and a manifest file beside them (`accounts-clean.csv.manifest.json`) that records the table the rows came from, the row and column counts, and checksums of the table and the file. The first row reads `LEG-0001,Northwind Traders,Retail,VA,301-555-0171,2016-09-04,150`. Exports hold real values: DataLoader++ does not mask data until the privacy studio (0.6.0).

### 6. Ask the Load Advisor

```bash
dlpp advise examples/load-scenario.json
```

`examples/load-scenario.json` describes loading 200 Accounts and 500 Contacts linked by an external ID. The advice says to load Account first, then Contact; to link them by the external ID; that both loads are small enough for REST Collections; roughly how many API requests they take; and what it could not check offline.

### Tidy up

```bash
dlpp workspace archive demo --unassigned
```

It asks you to confirm; in a script, add `--yes`. Archiving takes the workspace out of the lists; its files stay on disk in the data folder.

## Next steps

- **Connect an org.** Add the client and environment, then sign in with the Salesforce CLI (`dlpp login <environment> --method sf-cli --alias <your sf alias>`) or browser sign-in with an External Client App (`--method pkce`). See the [CLI guide](CLI_GUIDE.md).
- **Load.** Map the cleaned table to an object, check it against the org, create and approve a plan, and send it. On the command line you bring the mapping as a Data Loader `.sdl` file or an Excel mapping sheet (`dlpp mapping import`), then use `dlpp mapping check`, `dlpp plan create`, `dlpp plan approve` and `dlpp run`; in the app you can also map by drag and drop. In the app, Quick Load does it in one guided flow for a simple file; for a table you mapped and validated, Validate's Continue to Load opens Plan this load, where you check, type the approval code and press Run.
- **Read more.** [Features](FEATURES.md) lists what is in the app and the CLI. [Security and privacy](SECURITY_AND_PRIVACY.md) explains sign-in, approval and recovery.
