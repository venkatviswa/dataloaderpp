# INT-136: Sensitive field detection

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** PRV-01, PRV-05, §8.1
- **ADRs touched:** none
- **Size:** one day; core contracts, one engine, one service
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (the review screen is INT-144)

## Why

Before masking, a consultant needs to know which columns hold personal data. The app
points them out from the column names, the values' formats and a few dictionaries, so
nothing is missed because a header was unhelpful.

## Scope

- `core/privacy.py`: the §8.1 categories, built-in detectors (alias dictionaries, RE2
  patterns, a given-name dictionary), custom rules, confidence, redacted shapes, and the
  result contracts (`Candidate`, `FieldDetection`, `DetectionReport`).
- `engines/privacy_scan.py`: `scan_table` reads every value of every column in DuckDB,
  ten columns per query; patterns run as RE2 inside DuckDB; shapes are made in SQL.
- `application/privacy/detection.py`: `DetectionService.scan` keeps the report as a
  `DERIVED_RESTRICTED` artifact of the table (`privacy-scan/1`); wired into
  `offline_services`.

## Out of scope

- Salesforce sensitivity metadata (INT-137), classification overrides and policy coverage
  (INT-138), the review screen (INT-144) and `dlpp privacy scan` (INT-145).
- Local NER for names inside free text (PRV-07, P1, after 0.6.0).

## Constraints

- Every value is read (PRV-05). No record value reaches Python or the report: evidence is a
  shape such as `999-99-9999`, made in SQL.
- Ambiguous formats need the column name too (§8.3): nine digits are not a tax ID and a
  date is not a birthdate unless the name says so.
- A custom pattern is at most 200 characters and must compile as RE2; RE2's time grows only
  with the text read, so a pattern like `(a+)+b` can't make a scan hang.
- Synthetic data only in tests. Tests that must not change: none.

## Decisions made before starting

- Confidence: name and values agree 0.95; name with some matching values 0.8; name only
  0.75 (no value test) or 0.5 to 0.6 (value test found nothing); values only 0.8, 0.6 or
  0.4 by matching share. Levels: high from 0.85, medium from 0.6, low below.
- One candidate per category per field, best first.
- Free text: a named column, or at least 30% of values 80 characters or longer with spaces.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/privacy.py
- src/dataloaderpp/engines/privacy_scan.py
- src/dataloaderpp/application/privacy/__init__.py
- src/dataloaderpp/application/privacy/detection.py
- src/dataloaderpp/bootstrap.py
- tests/unit/test_privacy_detection.py
- tests/unit/test_detection_service.py
