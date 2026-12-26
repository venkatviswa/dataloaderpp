# INT-142: Privacy gate and redacted evidence report

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.6
- **ADRs touched:** none
- **Size:** one day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (the gate report screen is part of INT-144)

## Why

A masked table (INT-140, INT-141) is still unverified. Before it can go to a sandbox
(INT-143), the gate checks it against the policy and the table it came from and keeps a
report a reviewer can read; the reviewer's approval freezes the table, and any later
change to the table or the policy voids it.

## Scope

- `core/privacy_gate.py`: the §8.6 states (masked unverified, verified, blocked, masked
  approved, voided), `GateReport` (checks run, findings by check and severity, what
  happened to each field, counts by classification, scan scope, limitations, policy
  fingerprint, the masked table's checksum), `GateApproval` (reviewer label, checksum,
  policy fingerprint, how many review findings were accepted) and `approval_state`.
- `engines/privacy_gate.py`: `verify_masked` joins the source and the masked table row
  by row and checks every outgoing field:
  - execution: exactly the fields the plan sends, every row, nothing left empty that had
    a value;
  - output shape: pool words, the fictional phone range, the reserved email domain,
    tokens, approved fixtures, the redaction text, dates; generalizations and buckets
    are worked out again from the source and compared;
  - carry-over: a masked value equal to its source blocks, except values that were
    already safe (a reserved-domain email, a fictional phone, a value already in the
    fixture set, the redaction text). A first name, last name, city or postal code that
    happens to equal the source is noted; a row that keeps two or more original name
    or address values (a full name or street counts as two) blocks;
  - uniqueness: one made-up value per member or source value in unique fields;
  - consistency: one made-up value per member in fields that follow the identity key;
  - kept fields: the detectors run over the whole masked table; a kept field that still
    looks like an SSN, tax ID, government ID or account number blocks, anything else
    (and a field Salesforce marks sensitive, and approved free text) goes to review.
  - ZIP3 goes to review: it doesn't merge areas under 20,000 people the way HIPAA Safe
    Harbor does.
- `application/privacy/gate.py`: `PrivacyGateService`
  - `verify` also checks the masked table's checksum, that the policy is the one the
    coverage check saw, and that the coverage check has nothing unresolved; keeps the
    report as a restricted derived artifact of the masked table (`privacy-gate/1`).
  - `approve` needs a verified report, the reviewer's confirmation when there are review
    findings, and the same table and policy; keeps the approval (`privacy-approval/1`).
  - `status` gives the current state from the newest report: an approval whose table or
    policy changed since is voided. INT-143 asks it before a sandbox load.
- 4 new refusal codes in the CLI exit code table.

## Constraints

- Reports, approvals and logs hold field names and counts only, never a value.
- No new library.

## Out of scope

- Using the state at load time (INT-143); screens (INT-144); `dlpp privacy gate`
  (INT-145).
- Checks across objects (a token in Case that no Contact has) come with release
  (INT-143), which sees the whole load.
- Made-up names are checked against the pools in use when the gate runs; masking and
  gating with different Faker versions shows them as unknown values.

## Open questions

- None.
