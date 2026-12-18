# INT-118: Owner translation and the default owner on Map and Validate

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** XREF-01, XREF-03, XREF-04, DEC-12, GUI-04
- **ADRs touched:** none (ADR-013 cross-org translation is followed as written)
- **Size:** two to three days part-time
- **Status:** planned (after INT-117)
- **Mockup:** board 06 already draws the User.Email translation counts and the choice for values that don't match; check the page against it before building

## Why

Venkat, Dec 18: "Add 3 to 6 as intents", from a list of gaps left after INT-116 and INT-117. The validation service takes translation tables and a default owner (INT-030, DEC-12), and `dlpp xref build` and `dlpp validate` use them, but the Map and Validate pages don't offer them. Most real migrations carry owners by the source user's email, so the window can't do them today.

## Scope

- Map: an OwnerId row (and any User lookup) offers **Match owner by email**, which builds or reuses the translation table from the source email column against active target users (read-only query, bounded, by stable key).
- Map and Validate show the counts: matched, not found, ambiguous, inactive user. Values that don't match block by default (DEC-12); the page offers the plan's default owner (a user or a queue) or Exclude for them.
- Validate's checks and the plan carry the table version and the default owner, as the CLI already does; a changed table or a metadata refresh invalidates the plan.
- Reports name counts and statuses only, never source user IDs.

## Out of scope

- Translating other reference types by hand in the window (record types, queues by name): later.
- Falling back to the running user: never (XREF-03).

## Constraints

- No new library. Tests that must not change: `tests/security/`. Read-only queries only; nothing is written to Salesforce before the plan's approval.

## Open questions

- None yet.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/application/validation/service.py
- src/dataloaderpp/application/plans/service.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- tests/gui/*.py
- docs/**

## Tests first (proposed)

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_owner_translation_view.py | Match owner by email shows matched, not found, ambiguous and inactive counts | no option on the page |
| tests/unit/test_owner_translation_view.py | Unmatched owners block until a default owner or Exclude is picked | no choice offered |
| tests/unit/test_owner_translation_view.py | The plan carries the table version and default owner the page picked | not passed through |
| tests/unit/test_owner_translation_view.py | No source user ID appears in what the page shows | (guard) |
| tests/gui/test_map_owner_translation.py | The OwnerId row offers Match owner by email and shows the counts | no option |

## Done when

- [ ] The tests above pass
- [ ] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
