# INT-138: Masking policy file and coverage check

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** PRV-04, PRV-06, §8.5
- **ADRs touched:** none
- **Size:** one day; core contracts and check, TOML read and write, one service
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (the policy screen is INT-144)

## Why

Before anything masked can go to a sandbox, every outgoing field needs a classification
and a strategy. A policy file says that once per client project, and the coverage check
shows what it misses before masking runs.

## Scope

- `core/privacy_policy.py`: `MaskingPolicy` (the §8.5 shape), `FieldRule` with the
  strategy names and their settings, `check_coverage` and `CoverageReport` (bound to the
  policy fingerprint and the table artifact).
- `application/privacy/policies.py`: `parse_policy` and `policy_text` (TOML),
  `CoverageService.check`, which keeps the report as a derived artifact of the table.

## Rules the policy enforces

- Strict mode: a field the policy doesn't name blocks, or is dropped when
  `unknown_field_action = "drop"`. Detected free text takes `free_text_default`.
- Strict mode never allows raw export.
- Free text is dropped, nulled or redacted whole unless `approved_free_text` (PRV-06).
- A sensitive classification can't use `keep`.
- Synthetic email uses reserved domains (example.invalid by default); any other domain
  only as an `approved_sink`.
- Fixtures always block when used up. Each strategy names the settings it needs.
- The key reference is an opaque name such as `workspace-keyring/qa-mask-v1`, never key
  material.

## What the coverage check reports

- Blocking in strict mode (warnings in draft): unclassified field, object not in the
  policy, a required field dropped or nulled, a unique field given one value for every row.
- Warnings: a kept field that detection or the org label calls sensitive, a missing
  identity key.
- Information: free text defaulted, unknown field dropped, a rule for a field the table
  doesn't have.

## Out of scope

- Running the strategies (INT-140), keys (INT-139), the gate (INT-142), screens (INT-144),
  `dlpp privacy coverage` (INT-145), starter policies (INT-146).
- Relationship fields and record type mappings in coverage come with INT-141 and INT-143.

## Decisions made before starting

- TOML, not YAML (0.6.0 plan): no new library.
- Two modes: `strict_sandbox` and `draft`.

## Open questions

- None.
