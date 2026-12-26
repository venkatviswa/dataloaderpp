# INT-140: Masking strategies

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.2, §8.3, AC-04
- **ADRs touched:** none
- **Size:** one day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none

## Why

A covered policy (INT-138) says how each outgoing field is masked; this intent runs it.
The result is a masked table that later steps (the privacy gate, INT-142, and strict
release, INT-143) check before anything reaches a sandbox.

## Scope

- `core/masking.py`, value by value:
  - drop, null and fixed redaction (`[REDACTED]` or the rule's own text);
  - synthetic first, last and full names, streets, cities, postal codes and user names,
    picked from made-up pools through the client's key;
  - synthetic emails at `example.invalid` (or the reserved domain or approved sink the
    policy names) and phone numbers only in the fictional 555-0100 to 555-0199 range;
  - deterministic tokens (24 base32 characters, 120 bits) keyed by the token domain;
  - approved test fixtures: one fixture value per distinct value, given in key order;
    a run that needs more values than the set holds stops (AC-04);
  - date shift by a non-zero offset in the rule's range: one offset per entity (the
    object's `identity_key`) so chronology holds, or one per object without a key;
    a time after the date is kept;
  - generalization to year, month, 5- or 10-year age bands (90 and over in one band),
    ZIP3, or the state of the same address;
  - numeric buckets (the lower edge of the bucket).
  - `mask_plan`: one rule per outgoing field from a coverage report.
  - `FixtureSet` (client-approved, `approved = true`, values don't repeat).
- `engines/fake_rows.py`: `name_pools`, the only Faker use, from a fixed seed; the
  Faker version is part of the pool version.
- `engines/masking.py`: `mask_table` applies the plan to a parsed table, each distinct
  value worked out once; checks every rule before writing; keeps payload marks; counts
  unreadable values per field.
- `application/privacy/masking.py`: `MaskingService.run` needs a passing coverage report
  of the same policy fingerprint, table and object; reads the key from the keyring;
  stores the masked table as a restricted derived artifact (`privacy-mask/1`, treated as
  a table); logs ids and counts only. `parse_fixtures` reads a fixture set from TOML.
- 7 new refusal codes in the CLI exit code table.

## Constraints

- No value or key in a log, an error or the summary; summaries hold counts only.
- Government identifiers are never generated; only client-approved fixtures.
- No new library.

## Out of scope

- The same person across objects, kept allocation state, collision and truncation
  checks (INT-141).
- Marking a masked table verified (INT-142); release rules (INT-143); screens (INT-144);
  `dlpp privacy mask` (INT-145).
- Shuffling, perturbation and free-text NER (SPEC §8.2 defers them).
- ZIP3 areas with fewer than 20,000 people (HIPAA Safe Harbor turns them into 000) need
  census data the app doesn't have; the gate (INT-142) should flag ZIP3 for review.

## Open questions

- None.
