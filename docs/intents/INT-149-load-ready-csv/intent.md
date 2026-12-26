# INT-149: Download a load-ready CSV after Validate

- **Release:** 0.6.0 (privacy studio), on the current branch
- **SPEC IDs:** PREP-09, §11 V1 line ("native Data Loader-compatible mapping export if
  verified"), SQL-09/NBK-02 and the export policy for strict workspaces
- **ADRs touched:** none
- **Size:** one day
- **Status:** built locally Dec 26, 2026 (Venkat's "Yes, build all three"); not pushed
- **Mockup:** board 46 on the mockup canvas, page "Production and download (Dec 26)"

## Why

Venkat, Dec 26, 2026: "give ability to download data prior to loading in case people prefer
to use other tools to load after validating in our tool." The file has to be the same data
our own load would send, so Data Loader or another tool loads what Validate checked.

## Scope

- **The file.** Built by the same payload builder the load uses
  (`engines/serialization.bulk_parts` with the describe, settings and owners `SendService`
  gathers), so headers are Salesforce API names, transforms and mapping are applied, lookups
  by external key read `Account.DLPP_Key__c`, polymorphic lookups name the object, as `What:Opportunity.Key__c` on a
  Task (INT-116), and a field the mapping clears is `#N/A`. UTF-8, comma, LF.
- **Only ready rows.** Rows Validate blocked are left out and listed, with their reasons, in
  a manifest beside the file (object, operation, external ID field, mapping version, counts,
  file sha256). Every row blocked: no file, the button is off, the CLI exits 2. Not validated
  for this table and mapping: no file.
- **App.** "Download load-ready CSV" on the Validate result, beside Continue to Load.
- **CLI.** `dlpp export <table> --load-ready --mapping <v> --out <path>`.
- **Strict privacy workspaces.** Only a masked table that passed the privacy gate (the same
  StrictReleaseService check as a load) can be downloaded; an unmasked table is refused.

## Out of scope

- Changing the existing Export (clean CSV/Parquet) for strict workspaces: reported to Venkat
  first (see Open questions).
- A Data Loader `.sdl` mapping file.

## Constraints

- Nothing is sent to Salesforce; describe comes from the schema cache.
- The lookup header form (`Relationship.ExternalKey__c`) follows the Bulk API 2.0 header form.
  It has to be checked against the official Data Loader before this ships; until then the
  manifest says which form the file uses.
- Check with the official Data Loader, before this ships, how it reads blanks and `#N/A` as
  well as the lookup headers: that depends on its API mode (Bulk API 2.0, Bulk, SOAP) and its
  insert-null-values setting. The manifest and the screen text say which settings to use.
- Tests that must not change: all of `tests/security/`.

## Decisions made before starting

- The file holds what our load would send, from the same builder, never a second builder.

## Open questions

- [x] Board 46 as drawn? Yes ("Yes, build all three", Dec 26).
- [x] Today Export writes any table plain, an unmasked one in a strict workspace included,
      against SPEC line 249, SQL-09/NBK-02 and `allow_raw_export: false`. Fix that in this
      intent, in another, or leave it? Fixed in INT-151 (the third of "build all three").

## As built

- `engines/serialization.write_bulk_csv` writes the whole file from the same row builder
  `bulk_parts` uses (one shared iterator), so the bytes match what a load sends; a test
  checks that. Settings are the load's with insert nulls on, so a cleared field is `#N/A`.
- `application/exports/load_ready.LoadReadyService` runs on a Validate run: it keeps the
  clean rows (`ValidationService.keep_clean`), writes to a partial file in the data folder,
  writes the manifest atomically, then moves the file into place, and records an export.
- The manifest (`core/exports.LoadReadyManifest`, kind `load_ready`) holds IDs, hashes,
  the mapping ID, version and hash, counts, the 1-based row numbers left out with their
  codes, the headers, and the Data Loader note. No value from a row.
- Data Loader, checked on Salesforce's own pages (Configure Data Loader; Use Bulk API):
  with Use Bulk API or Use Bulk API 2.0 on, empty cells are ignored on update and `#N/A`
  sets null; Insert null values isn't available with Bulk API on. So the file is for Data
  Loader with Bulk API on, and the screen tooltip and the command say so. The lookup header
  form `Relationship.ExternalKey__c` isn't confirmed for Data Loader; the note says that.
- App: Download load-ready CSV in the Validate footer after Export clean rows. It is off
  until Validate has run on this table and mapping, after a change, or when every row is
  blocked; its tooltip names the counts and the Data Loader note.
- CLI: `dlpp export TABLE FILE --load-ready --mapping M [--mapping-version N] --env E`.
  Two changes from board 46: the file is the positional FILE argument, as for every
  export, not `--out`; and "every row blocked" exits 10 (validation blocked), because 2
  means a usage error.
- Strict workspaces: `StrictReleaseService.check_export` runs on the validated table and
  on the clean table, with the mapping check, before anything is written; refusals exit 11.

