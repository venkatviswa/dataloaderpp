# INT-135: Fake data for one object

- **Release:** 0.5.0 (traceability, MCP and test data)
- **SPEC IDs:** §2 (one-object fake data in 0.5.0; parent-child fake data in 0.8.0), §9.2 (describe, unknown metadata), §16 stack (Faker with controlled fixtures), CLI-01, CLI-04, CLI-08, STD (synthetic data only)
- **ADRs touched:** none
- **Size:** two to three days part-time
- **Status:** in progress, Dec 25, 2026 (moved from the backlog into 0.5.0 by Venkat, Dec 25: "Yes, add all three", "Yes, send it", "Can you start building 0.5 meanwhile ?"; library "Yes, add Faker", Dec 25)
- **New library:** `faker` 40.83.0 (MIT; needs `tzdata` on Windows only). Venkat said yes on Dec 25 over Mimesis and over a home-made generator.

## Why

Testing a load needs rows that look real and pass the org's rules: required fields filled, picklist values the org accepts, text within each field's length, emails that never reach a real inbox. Today people copy production rows and mask them, or type rows by hand. DataLoader++ already keeps each object's describe on the computer, so it can make such rows itself, with no sign-in and nothing sent to Salesforce.

## Scope

- `dlpp fake <Object> <environment...> --workspace W --rows N [--seed S] [--locale L] [--required-only] (--client C | --unassigned)` (new command): reads the object's describe from the schema saved on this computer (never from the org), makes N rows and stores them in the workspace as a new table, through the same import path a CSV takes. The table's columns are the fields' API names, so Map's auto-map matches them and the usual Validate, plan, approve and load steps follow. Nothing is loaded by this command.
- Which fields get a value (`core/fake_data.py`, no library): fields Salesforce lets a person set on create, that aren't formulas, auto numbers, IDs, lookups, files (base64), compound fields, geolocation or encrypted text. With `--required-only`, only fields that must have a value. Each skipped field is listed with its reason.
- Values (`engines/fake_rows.py`, the only module that imports Faker):
  - Picklists and multi-select picklists use only active values from the describe; a dependent picklist takes a value allowed for its controlling field's value.
  - Text, phone, URL, number, currency, percent, date, date/time, time and checkbox values fit the field's type, length, precision and scale.
  - Emails are made from the row's made-up name and row number, so no two repeat, and every address ends in `@example.com`.
  - Phone numbers use the 555-0100 to 555-0199 range that North American phone numbering keeps for fiction.
  - URLs use `www.example.com`.
  - Each address prefix (Billing, Shipping, Mailing, Other, or none) gets one made-up address per row: for en_US the ZIP code belongs to the state. When the org uses state and country picklists, the state code is one the org allows for the country code, and the plain State and Country text fields are left out so they can't disagree.
  - Unique and external ID fields get values that don't repeat within the table.
  - First name, last name and company stay the same across a row's fields.
- The same seed, describe, locale and Faker version give the same rows again; each column has its own seed taken from the seed and the field name, so adding a field doesn't change the others.
- Required fields that this command can't fill (for example a required lookup) are listed, and the command exits 1 (findings) after storing the table, because a load of those rows would fail.
- Limits: 1 to 50,000 rows. Locales: en_US (default), en_GB, en_CA, en_AU, en_IN, de_DE, fr_FR, es_ES.

## Out of scope

- Parent and child records, lookups and Composite Graph seeding (0.8.0 Sandbox seeding).
- A screen in the app: a mockup board comes first, then the screen, in a later part of this intent.
- Record types (rows use the default), validation rules, duplicate rules and triggers in the org, which may still reject some rows.
- Masking real data (0.6.0 Privacy studio) and a saved generation manifest (the sampling manifest of 0.8.0).

## Constraints

- Synthetic data only; no live Salesforce call. The describe comes from the saved schema; an object that was never pulled is refused with the usual "`dlpp schema pull` fetches them" message.
- Privacy: logs carry counts and IDs, never a field name, object name or value. Command output names fields (as `dlpp mapping check` does) but holds no row values.
- `faker` is imported only in `engines/fake_rows.py` (a new import contract).
- Memory: rows are made column by column with Polars; 50,000 rows by about 50 fields must fit in the app's normal memory guard.

## Done when

- `dlpp fake Contact ... --rows 1000 --seed 7` stores a 1,000-row table twice with identical contents; a different seed gives different rows.
- Every value fits its field's type and length; picklist values are active ones; dependent picklists respect their controller; emails are unique and end in `@example.com`; en_US ZIP codes match their states; state codes are allowed for their country code.
- Read-only, formula, lookup and other skipped fields are listed with reasons; a required field that can't be filled gives exit 1.
- An object not in the saved schema is refused, with nothing stored.
- Unit and CLI tests pass; full gate green before the intent closes.
