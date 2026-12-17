# INT-099: State and country picklists

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** VAL-03, VAL-06, MAP-02, §7.2
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done
- **Mockup:** none; checks in Validate and a rule in Auto-suggest

## Why

Venkat's live run, Dec 17: 100 Accounts from the test file failed with FIELD_INTEGRITY_EXCEPTION on BillingState. The file holds two-letter state codes (VA, WI) and his Developer Edition has state and country picklists on, so BillingState takes only full state names and the codes belong in BillingStateCode. Validate passed every row because in the describe BillingState is a plain text field; it never read BillingStateCode. Auto-suggest linked the column to BillingState by its name.

## Scope

- `engines/preflight.py`: when the describe holds a Code picklist beside a mapped state or country name field (BillingState and BillingStateCode, ShippingCountry and ShippingCountryCode, MailingState and so on), check the values: a value that is a code sent to the name field blocks the row with "This org uses state picklists: map this column to BillingStateCode."; a value that is neither a listed name nor a code blocks it as not on the list; state codes are checked against the country (dependent values) where the country is mapped. A state code sent with no country code beside it blocks the row with "Add BillingCountryCode: a state code needs a country code." (his third run, with BillingStateCode and BillingCountry by name, was refused on BillingStateCode).
- `engines/mapping.py` (Auto-suggest): when the org has the Code field and most sampled values match its codes, suggest the Code field instead of the name field.
- Help and the test data README: say what state picklists change.

## Out of scope

- Anything beyond the bug as found in the hand test; layout changes wait for the Import and Map cleanup on the mockup canvas.

## Constraints

- No new library. Tests that must not change: `tests/security/`.
- Synthetic data only; no live Salesforce calls in tests.

## Decisions made before starting

- None.

## Open questions

- None.

## Files that change

- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/core/preflight.py
- src/dataloaderpp/engines/mapping.py
- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/help/*.md
- tests/unit/*.py
- tests/gui/*.py
- tests/fixtures/**
- docs/**

## Departures

- `src/dataloaderpp/application/mappings/service.py`: gains `samples` (the first 200 values of each column, as text, in memory only), and `suggest` takes them; Auto-suggest needs a few values to tell codes from names.
- `src/dataloaderpp/ui/mapping_view.py`: Auto-suggest passes the table's samples to the mapping service.
- `src/dataloaderpp/application/quick_load/service.py`: Quick Load's first mapping passes the samples too, so it doesn't repeat the bug.
- `src/dataloaderpp/core/advisor.py`: words for the three new check codes, which every check must have.
- `src/dataloaderpp/ui/help/FEATURES.md` and `docs/FEATURES.md`: the help row and paragraph for state and country picklists (the two copies stay the same).

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_preflight_engine.py | Codes sent to BillingState with the picklist on are blocked, naming BillingStateCode | Pass |
| tests/unit/test_preflight_engine.py | A state code not valid for the country is blocked | Pass |
| tests/unit/test_preflight_engine.py | With picklists off, codes in BillingState still pass | Pass (unchanged) |
| tests/unit/test_mapping_engine.py | Code-like values suggest BillingStateCode | Suggests BillingState |

## Done when

- [x] The bug as found no longer happens, and the tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit

## What changed from the plan

- The checks live in three new codes rather than reusing the picklist codes, so Validate can name the Code field to use. The state code against its country was already checked by the dependent picklist check; a test now covers it.
- Name and code matching ignores case and surrounding spaces.
- `core/preflight.py` holds `address_code_field`, which both the preflight and Auto-suggest use.
