# INT-146: Starter policies

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.7, PRV-04, PRV-06
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** board 42 shows the starters as "Off until reviewed"; the screen comes with
  INT-144

## Why

§8.7 asks for industry templates shipped as editable proposals, disabled until reviewed.
A consultant starting a new client should not write every rule from nothing, and should
not be able to load with a template nobody has read.

## Scope

- Five rules files in `application/privacy/starters/`: general CRM (Contact, Lead,
  Account, Case), healthcare (member, record number, claims, notes), financial services
  (tax ID, income, bank details), insurance (policyholder, policy, claim, beneficiary)
  and public sector (citizen ID, household, eligibility).
- Each starts with notes: a proposal, not advice; it can't know the org's custom fields or
  the client's rules; custom field names ending `__c` are made-up examples.
- Every starter is in draft mode. **A draft policy can't approve a masked table**: the
  gate's approve refuses it (`privacy_gate_draft_policy`, exit 3) until someone sets
  `mode = "strict_sandbox"`. That is what "off until reviewed" means here. A draft can
  still scan, cover, mask and run the gate, so the policy can be tried before review.
- `application/privacy/starters.py`: `STARTERS`, `starter_text`, `starter_policy` and
  `starter_copy`, which keeps the notes and takes its own policy ID, namespace and key
  reference (checked by parsing the result).
- CLI: `dlpp privacy starter list` and `dlpp privacy starter copy NAME FILE
  [--policy-id --namespace --key-ref]`; the copy never replaces a file.
- Government IDs use approved test fixtures (the run stops when a set runs out); free
  text is dropped or redacted; only business attributes and non-sensitive fields are kept.

## Constraints

- Synthetic examples only: a test checks no starter holds an ID, phone or email shape.
- No new library.

## Out of scope

- The policy editor screen that shows the starters (INT-144).
- Starters for other industries, and community contributions.
