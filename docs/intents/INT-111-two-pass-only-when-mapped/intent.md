# INT-111: Warn about two passes only for a self-lookup the load fills

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** ADV-02, LDS-01, GUI-05
- **ADRs touched:** none
- **Size:** an hour
- **Status:** done
- **Mockup:** none

## Why

Venkat's hand test, Dec 17: the Load plan for his Account upsert warned "Account.ParentId point back into Account, so the load needs two passes" though his mapping has no ParentId. The advisor took every createable lookup from the describe as part of the load, mapped or not, so any Account load got the warning.

## Scope

- `core/advisor.py`: `advise(..., loaded=)` names the fields each object's load fills. A lookup the describe shows but the load leaves out is not a relationship of this load: it orders nothing, links nothing and needs no second pass. Names are matched without regard to case. With no `loaded`, as from a scenario file or the Advisor page, nothing changes.
- `application/advisor`: `AdvisorService.advise(..., loaded=)` passes it on.
- `application/quick_load`: the check passes the mapping's target fields, so the Load plan and `dlpp plan` warn only for a self-lookup that is mapped.

## Out of scope

- The Advisor page and `dlpp advise`, which read a scenario with no mapping.

## Constraints

- No new library. Tests that must not change: `tests/security/`.

## Decisions made before starting

- Declared relationships in a scenario file stay as declared.

## Open questions

- None.

## Departures

- None.

## Files that change

- src/dataloaderpp/core/advisor.py
- src/dataloaderpp/application/advisor/service.py
- src/dataloaderpp/application/quick_load/service.py
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- tests/unit/*.py
- docs/**

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| tests/unit/test_two_pass_only_when_mapped.py | Account with ParentId in the describe, mapping without it: no two-pass line | `advise` takes no `loaded` |
| tests/unit/test_two_pass_only_when_mapped.py | ParentId mapped: one two-pass line naming Account.ParentId | as above |
| tests/unit/test_two_pass_only_when_mapped.py | Loaded names in another case still match | as above |
| tests/unit/test_two_pass_only_when_mapped.py | No `loaded`: the warning as before | (guard) |
| tests/unit/test_two_pass_only_when_mapped.py | `AdvisorService` passes `loaded` on | `AdvisorService.advise` takes no `loaded` |
| tests/unit/test_two_pass_only_when_mapped.py | Quick Load's check passes the mapping's targets | as above |

## Done when

- [x] The tests above pass
- [x] Full gate green (`bash scripts/check.sh`): see `evidence/gates.md`
- [x] Red run saved in `evidence/` and quoted in the report
- [x] Screenshots: none; no screen changed its look, the Load plan only loses a wrong line (the tests show it)
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
