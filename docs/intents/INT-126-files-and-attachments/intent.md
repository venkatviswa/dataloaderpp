# INT-126: Load files and attachments (ContentVersion, Attachment, Document)

- **Release:** 0.7.0 (loader completion; placed in 0.6.0 Dec 19, 2026, moved to 0.7.0 Dec 25, 2026 by Venkat). SPEC lists Files via ContentVersion at P2 and V1.x "selected file transfer"; this brings it into 0.7.0
- **SPEC IDs:** Files via REST/ContentVersion (P2), privacy rule "attachments are not supported in V1"
- **ADRs touched:** likely a new ADR for file handling and privacy mode
- **Size:** four to six days part-time; split into 126a (ContentVersion) and 126b (Attachment and Document)
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6")
- **Mockup:** needs boards for the file-folder picker on Map and the file preflight on Validate

## Why

Migrations often carry files: contracts, scans, notes. People need to load them with their records in the same run. Bulk API 2.0 can't carry binary data, so this uses REST multipart.

## Scope

126a, ContentVersion:
- New `connectors/salesforce/files.py`: REST multipart insert (`multipart/form-data`, a JSON part with the fields and a binary part named `VersionData` with a filename), streaming the file from disk. sObject Collections multipart for many small files, up to 500 MB per request.
- Map: a "File path" source column type and a "Files folder" picker; paths are relative to that folder. Fields: `PathOnClient`, `Title`, `FirstPublishLocationId` (parent record), optional `Description`.
- Validate/preflight: every file exists, is inside the chosen folder (no `..` escapes), and is under 2 GB.
- Load: journal per file, results joined into reconciliation (ContentVersion ID, ContentDocumentId).
- Privacy: blocked in strict privacy mode; file contents and names never logged.

126b, Attachment and Document:
- Attachment: `Body`, `ParentId`, `Name`, 500 MB limit.
- Document: `Body`, `FolderId`, `Name`, 500 MB limit; note it shows only in Classic.
- Optional `ContentDocumentLink` rows for extra shares after insert.

Both:
- Validate refuses mapping a base64 field as text (if INT-125 didn't add it).

## Out of scope

- New versions of an existing file (`ContentDocumentId` update).
- Downloading files out of Salesforce.
- Bulk API 1.0 zip batches (10 MB limits).
- Masking file contents (privacy studio, later).

## Constraints

- Files never enter Polars or DuckDB; only paths do.
- Memory flat while sending a 2 GB file (stream from disk).
- Budget: each REST call counts against DailyApiRequests; show the count before the run.
- No new libraries (multipart built on the existing transport).

## Decisions made before starting

- Route: REST multipart, not Bulk 1.0 zip.
- Paths relative to one chosen folder per mapping.

## Open questions

- [ ] Default sharing for loaded files: `FirstPublishLocationId` only, or also a `ContentDocumentLink` with `Visibility=AllUsers`?
- [ ] Should strict privacy mode block files or allow them with a warning?
- [ ] Spec change: move Files from P2 and V1.x into 0.7.0, and revise the privacy rule "attachments are not supported in V1" in an ADR before this is built (his call).

## Files that change

- src/dataloaderpp/connectors/salesforce/files.py
- src/dataloaderpp/connectors/salesforce/transport.py
- src/dataloaderpp/core/routing.py
- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/application/jobs/*
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/validation_view.py
- tests/unit/test_salesforce_files.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_salesforce_files.py | a 3 MB file is sent as multipart with VersionData named and filename set | no connector |
| test_salesforce_files.py | a 2.1 GB file is refused in preflight; a `../x.pdf` path is refused | no check |
| test_salesforce_files.py | a Collections request of 20 small files stays under 500 MB and splits when it would pass | no splitter |

## Done when

- [ ] 126a: ContentVersion rows with files load and reconcile, linked to their parent records
- [ ] 126b: Attachment and Document rows load and reconcile
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
