# INT-125: Lock-friendly Bulk order and record-size preflight

- **Release:** 0.7.0 (loader completion; placed in 0.5.0 Dec 19, 2026, moved to 0.7.0 Dec 25, 2026 by Venkat)
- **SPEC IDs:** §9.3 (Bulk ingest), Load Advisor rules, preflight checks
- **ADRs touched:** none
- **Size:** one day part-time
- **Status:** planned (added Dec 19, 2026 from the Bulk API 2.0 parity review; Venkat: "Rest we can plan for 0.5 or 0.6")
- **Mockup:** none beyond an Advisor card line

## Why

Loading child records in parallel causes "unable to lock row" errors when rows for the same parent land in different batches. The guide's main fix is to sort child rows by parent. People also need to hear about record-size limits before a job is sent, not after.

## Scope

- `engines/serialization.py`: when writing Bulk CSV for an object with a parent lookup in the mapping (for example Contact.AccountId, AccountTeamMember.AccountId, OpportunityLineItem.OpportunityId), sort rows by that parent key. Use the first master-detail field if there is one, else the first mapped lookup. Parts (INT-119) keep each parent's rows in one part where the size allows.
- `core/advisor.py`: hint for lock-prone loads (child objects, User, ownership changes, role or territory changes), naming the sort the app applies.
- `core/reconcile.py` and the retry screen: a "Retry lock errors only" preset that selects rows failed with UNABLE_TO_LOCK_ROW.
- `engines/preflight.py`: refuse a Bulk job whose header row passes 32,000 characters, whose any record passes 400,000 characters, or whose field count passes 5,000, naming the row.
- Optional, same commit if he wants it: Validate refuses a base64 target field until INT-126 lands.

## Out of scope

- Serial mode (Bulk 1.0, 0.9.0 since the Dec 25 release order).
- Automatic Record Lock Handling (a Salesforce pilot).

## Constraints

- The sort changes row order in the CSV only; reconcile matches by key, not order, so results are unchanged.
- Sorting must stream (Polars sort on the lazy frame), within the INT-053 memory guard.
- Tests that must not change: reconcile and serialization cases that don't involve a parent lookup.

## Decisions made before starting

- Sort is on by default, with a Load settings switch to turn it off.
- Sort key choice: master-detail first, then first mapped lookup; no sort when neither is mapped.

## Open questions

- [ ] Include the base64 guard here or keep it for INT-126?

## Files that change

- src/dataloaderpp/engines/serialization.py
- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/core/reconcile.py
- src/dataloaderpp/core/load_settings.py
- tests/unit/test_serialization_engine.py
- tests/unit/test_preflight_engine.py
- tests/unit/test_core_advisor.py
- tests/unit/test_core_reconcile.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| test_serialization_engine.py | Contacts mapped with AccountId come out grouped by AccountId | input order kept |
| test_preflight_engine.py | a 33,000-character header and a 401,000-character record are refused | passes preflight |
| test_core_reconcile.py | "lock errors only" selects only UNABLE_TO_LOCK_ROW rows | no preset |
| test_core_advisor.py | AccountTeamMember load gives the lock hint | no rule |

## Done when

- [ ] Child loads are sorted by parent by default, with a switch to turn it off
- [ ] The three Bulk record limits are checked before a job is sent
- [ ] Full gate green (`bash scripts/check.sh`)
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
