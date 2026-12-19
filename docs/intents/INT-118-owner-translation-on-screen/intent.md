# INT-118: Owner translation and the default owner on Map and Validate

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** XREF-01, XREF-03, XREF-04, DEC-12, GUI-04
- **ADRs touched:** none (ADR-013 cross-org translation is followed as written)
- **Size:** two to three days part-time
- **Status:** done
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

## Decisions made while building

- What was already there didn't do this. INT-030's translation tables map source-org record IDs to target IDs; nothing applied them at load, the plan's translation version was never set, and `dlpp validate` didn't read them. So the intent's "as the CLI already does" didn't hold, and owner matching is built as its own small table instead.
- A user match table (`users-` plus 16 hex) is saved in the workspace (`user-matches/`, owner-only, write-once) for one target field: each distinct value in lower case, matched by Email, Username or FederationIdentifier against User, with the outcome (one active user, 2+ active users, only an inactive user, none) and the default owner's ID. It holds the target org ID and is used only for that org. Reports and the page show counts and the file's own values; no user ID is shown.
- The mapping file gains `match_user_by` on a field (`email`, `username`, `federation_id`) and `default_owner` on the mapping (`user:<username>` or `queue:<API name>`); both are left out of the file and its checksum when unset, so older mappings keep their checksum.
- Map's Match parent by picker reads **Match owner by** on a lookup that can point at User: Record ID, Email, Username or Federation ID. A column of emails shows Pick how until one is picked. The inspector's translation box (board 06) has Check owners, which reads the org's users that hold the column's values, read-only, off the window's thread; then the counts, a chip for what doesn't match, "For values that don't match" (Block those rows in Validate, Use this user, Use this queue) and "See the N values and their rows".
- Board 06's "Exclude those rows (with a manifest)" is Block here: Validate's existing keep-clean step leaves blocked rows out with their manifest, so a third choice would do the same thing twice.
- Changing the default owner needs Check owners again, because the table holds the default owner's ID.
- Validate applies the newest saved table for the field and org: values that didn't match block (or take the default owner as a warning); with no table they are not checked. The plan freezes the table's version as its translation version and the default owner as a setting. At send, the emails are swapped for user IDs; if that table version is gone or was replaced, the send stops with a new refusal, `owners_changed` ("Validate again and create the plan again").
- The CLI has no command to check owners in this intent. `dlpp validate` and `dlpp plan create` use the tables Check owners saved on Map; without one, owner rows are not checked and the plan can't be sent.
- Validate's words for a missing translation and an unchecked one now cover owners ("For owners, use Check owners on Map").

## Open questions

- None.

## Files that change

- src/dataloaderpp/ui/mapping_page.py
- src/dataloaderpp/ui/mapping_view.py
- src/dataloaderpp/ui/validation_page.py
- src/dataloaderpp/ui/validation_view.py
- src/dataloaderpp/ui/app.py
- src/dataloaderpp/application/validation/service.py
- src/dataloaderpp/application/plans/service.py
- src/dataloaderpp/application/mappings/service.py
- src/dataloaderpp/application/mappings/__init__.py
- src/dataloaderpp/application/jobs/send.py
- src/dataloaderpp/application/quick_load/service.py
- src/dataloaderpp/core/mapping.py
- src/dataloaderpp/core/mapping_versions.py
- src/dataloaderpp/core/xref.py
- src/dataloaderpp/core/journal.py
- src/dataloaderpp/core/quick_load.py
- src/dataloaderpp/engines/user_match.py
- src/dataloaderpp/engines/preflight.py
- src/dataloaderpp/engines/xref.py
- src/dataloaderpp/engines/serialization.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/cli/commands/plans.py
- src/dataloaderpp/schemas/mapping.schema.json
- src/dataloaderpp/ui/help/*.md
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
| tests/unit/test_owner_translation_view.py | Unmatched owners block until a default owner is picked | no choice offered |
| tests/unit/test_owner_translation.py | The plan carries the table version and default owner the page picked | not passed through |
| tests/unit/test_owner_translation_view.py | No source user ID appears in what the page shows | (guard) |
| tests/gui/test_map_owner_translation.py | The OwnerId row offers Match owner by email and shows the counts | no option |
| tests/unit/test_user_match.py | The user match table: one active user, 2+, inactive only, none; default owner; picking a table by org | no module |
| tests/unit/test_owner_translation.py | Validate blocks, Collections and Bulk send user IDs and never emails, a replaced table stops the send | no option |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
