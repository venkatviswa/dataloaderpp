# INT-116: Link a lookup to its parent by a key on Map and Quick Load, polymorphic fields included

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** XREF-07, VAL-04, VAL-06, ADV-03, QL-03
- **ADRs touched:** none
- **Size:** two to three days part-time
- **Status:** planned (after Venkat's Dec 18 hand tests)
- **Mockup:** one board on the canvas before the build: a lookup row with its Match parent by picker, and a polymorphic row with its parent object

## Why

Venkat, Dec 18: "We need to handle relationships sometimes. Bulk api supports them." (Salesforce's relationship fields in data files), then "Yes add this and also the bulk api polymorphic mapping thing as two intents to do."

What already works, read in the code on Dec 18: a mapping entry can carry `lookup` (parent object and key field, `core/mapping.py`). The serializer then writes the native relationship instead of an ID: the Bulk CSV header `Relationship.Key` and, on REST Collections, a nested parent object with its type (`engines/serialization.py`). Validate already checks every key against the org and blocks missing or ambiguous parents (INT-028). A Data Loader `.sdl` line such as `Account_Key=Account:DLPP_Key__c` or `Object:Relationship.Key` sets the lookup on import (`engines/sdl_import.py`).

What is missing:

1. The Map page has no way to set it. A lookup row says the column must hold record IDs; the only way in is an imported `.sdl` or an edited mapping file.
2. A polymorphic lookup (WhoId, WhatId, OwnerId to a queue) by key is refused on Bulk 2.0 (`ReferenceUnsupportedError`), though Salesforce takes the header `ObjectType:Relationship.Field`.
3. Quick Load can't link by key (the known gap in BUILD_PLAN).

## Scope

- Map: each lookup row gets a **Match parent by** picker: Record ID (today's behaviour), or a field of the parent that can find one record (external ID or idLookup, from the parent's cached describe). A polymorphic field asks for the parent object first. The choice is saved in the mapping version like any other change.
- Auto-suggest fills the picker when the parent has exactly one external ID field and the column name matches it or the relationship name; it never applies a suggestion without review.
- Bulk 2.0: a polymorphic lookup by key is written as `ObjectType:Relationship.Field` (object API name, API 57.0 or later); the refusal is removed for that case.
- Validate: confirm INT-028's parent check covers a key picked on Map and a polymorphic parent; a row whose parent is missing stays blocked before anything is sent.
- Quick Load: the mapping step gets the same picker.
- Load Advisor: its parent-linking advice (ADV-03) names the key; "Use this key" fills the picker on Map.
- CLI: `dlpp mapping` shows the parent key per lookup in its text output.

## Out of scope

- Creating an external ID field in the org (the app reads metadata; it never changes it).
- Cross-org reference translation tables (§10.1).
- Composite Graph.

## Constraints

- No new library. Tests that must not change: `tests/security/`. Read-only against the org until Load, as today.

## Decisions made before starting

- Venkat asked for this in the build on Dec 18. SPEC DEC-14 had placed XREF-07 (B1) in V1; this brings it into the MVP.

## Open questions

- None yet; the mockup board comes first.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/quick_load_page.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/ui/advisor_view.py
- src/dataloaderpp/engines/serialization.py
- src/dataloaderpp/engines/mapping.py
- src/dataloaderpp/core/load_settings.py
- src/dataloaderpp/cli/commands/mapping.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_parent_key_choices.py | A lookup row offers Record ID plus the parent's external ID and idLookup fields | no choices |
| tests/unit/test_parent_key_choices.py | A polymorphic field asks for the parent object, then its keys | as above |
| tests/unit/test_bulk_polymorphic_header.py | A polymorphic lookup by key writes `Contact:Who.DLPP_Key__c` on Bulk 2.0 | refused |
| tests/unit/test_parent_key_choices.py | Saving keeps the pick in the next mapping version | no pick |
| tests/unit/test_lookup_validation*.py | A key picked on Map is checked against the org; a missing parent blocks its row | (guard) |
| tests/gui/test_map_parent_key.py | Map shows the picker on lookup rows and saves it | no picker |
| tests/gui/test_quick_load_parent_key.py | Quick Load's mapping step links Contact to Account by `DLPP_Key__c` | no picker |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] Screenshots in `evidence/screenshots/`
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
- [ ] Venkat's hand check: 02 Contacts linked by `Account.DLPP_Key__c` from the Map page, and from Quick Load
