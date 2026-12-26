# INT-137: Salesforce sensitivity labels

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** PRV-02
- **ADRs touched:** none
- **Size:** half a day; one connector, one service, detection fed
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (shown on the review screen, INT-144)

## Why

Many orgs already label fields with a Data Sensitivity Level and Compliance
Categorization tags. Describe calls don't return them, so the app reads them and shows
them beside its own detection, so a field the org calls Restricted isn't missed.

## Scope

- `core/privacy.py`: `FieldSensitivity`, `ObjectSensitivity`, `SensitivitySource`;
  `FieldDetection.org`, and an org label alone flags a column (Confidential, Restricted,
  MissionCritical or any compliance tag).
- `connectors/salesforce/sensitivity.py`: one read-only SOQL query on `FieldDefinition`
  per object through the workbench's REST reader; the object name is checked as an API
  name first; odd labels are left out.
- `application/privacy/sensitivity.py`: `SensitivityService`, cached as
  `sensitivity/{object}` in the environment's schema cache; offline, a miss is refused.
- `ConnectedReads.sensitivity`; `scan_table` and `DetectionService.scan` take the labels.

## Out of scope

- Showing the labels (INT-144) and `dlpp privacy scan --object` (INT-145).
- Writing labels back to the org: never.

## Constraints

- Read-only: one GET query per object, no write call.
- Log lines carry counts only; labels and field names stay out of logs.
- No live Salesforce call in tests (fake reader).

## Decisions made before starting

- A column carries a label when its name is the field's API name, any case. Mapped
  names come with the review screen.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/privacy.py
- src/dataloaderpp/connectors/salesforce/sensitivity.py
- src/dataloaderpp/application/privacy/sensitivity.py
- src/dataloaderpp/application/privacy/__init__.py
- src/dataloaderpp/application/privacy/detection.py
- src/dataloaderpp/engines/privacy_scan.py
- src/dataloaderpp/bootstrap.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_sensitivity_labels.py
