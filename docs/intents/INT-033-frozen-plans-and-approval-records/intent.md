# INT-033: Frozen plans and approval records

- **Release:** 0.4.0 (MVP loader)
- **SPEC IDs:** CLI-05 (frozen, hashed plan; approval bound to the exact hash), CLI-06 (any change to artifact, mapping, settings, translation table or binding voids the approval), XREF-05 (translation version in the hash), CON-04 (production read-only by default), §11.2 (Draft, Preflighted, Approved), §11.5 (settings in the plan), AC-11 (plans and approvals survive a restart), AC-24 (archived entries cannot launch new jobs)
- **ADRs touched:** none
- **Size:** one or two days part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Before any record is written to Salesforce, the user should see exactly what will run and approve that, and nothing else. A plan freezes the file, the mapping, the settings and the target into one hash; an approval is tied to that hash, so if anything changes after the approval, the run refuses and asks for a new one. Production stays read-only unless the user has set that environment to allow writes.

## Scope

- `src/dataloaderpp/core/models.py`: `ExecutionPlan` gains `mapping_sha256` (the hash of the mapping's canonical JSON, from `mapping_sha256()`) and `translation_version` (optional until INT-030 builds translation tables). Both are in `plan_hash`.
- `src/dataloaderpp/core/plans.py` (new):
  - `PlanRequest`: what the caller asks to plan: artifact ID, mapping hash, target environment, org ID, binding ID, profile ID, operation, API version, settings, translation version, policy version. The artifact's checksum is never taken from the caller: the service reads it from the workspace.
  - `confirmation_phrase(plan, environment)`: what the user types to approve. For a sandbox, developer or scratch environment, the first 8 characters of the plan hash. For production (only when it was set to read-write), the environment's alias, a space, then those 8 characters.
  - `PlanStore` protocol: record and read plans and approvals in the workspace.
  - Errors: `environment_read_only`, `plan_not_found`, `plan_target_mismatch` (the environment belongs to another client, or the workspace has no client), `confirmation_mismatch`, `plan_changed`.
- `src/dataloaderpp/application/plans/service.py` (new): `PlanService`:
  - `create(workspace_id, request, *, active_client)`: checks the workspace, the artifact (it must exist in that workspace), the environment and its org family and client (active, same client as the workspace, read-write), then freezes and stores the plan.
  - `show(workspace_id, plan_id, *, active_client)`: the plan, its approvals, whether one still covers it, and the confirmation phrase.
  - `approve(workspace_id, plan_id, *, typed, approved_by, method, active_client)`: records an approval only when `typed` matches the confirmation phrase. The method is UI or terminal; there is no other.
  - `require_approved(workspace_id, plan_id, current, *, active_client)`: the gate every write path (INT-036 onward) calls before submitting. It rebuilds the hash from the current request and the artifact's current checksum; any difference raises `plan_changed`. It re-checks that the environment is still active and read-write, then needs an approval that covers the plan, else `approval_mismatch`.
- `src/dataloaderpp/infrastructure/workspace/state_migrations.py`, `store.py`: schema version 9 adds `plans` and `approvals` tables to `state.sqlite`. Rows are never deleted or updated (triggers), so the history of what was approved stays attributable.
- `src/dataloaderpp/cli/exit_codes.py`: the new error codes (`approval_mismatch` already exits 14).

## Out of scope

- `dlpp plan create|show` and `dlpp run` with typed confirmation, and the test that `--yes` never approves: INT-045.
- The job state machine past Approved (Submitting, Running, Unknown and the rest): INT-036.
- Translation tables themselves: INT-030 (blocked on DEC-12). The plan takes their version now.
- Connection profiles and bindings: INT-020 to INT-023. The plan takes their IDs now; a rebind gives a new binding ID, which voids the approval.
- Unattended (CI) runs with pre-approved plans: V1, per DEC-06.
- Privacy gate checks before a write: 0.6.0 (0.5.0 before the Dec 25 release order).

## Constraints

- Core imports stdlib and Pydantic only; application imports core only (stores come in through the protocol). No new library.
- `state.sqlite` keeps IDs, hashes, setting names and values, the operation and times. Never a record value, a file name or a query literal (ENC-06). `approved_by` is the name the UI or terminal gives (the signed-in OS user), kept for attribution (AC-24).
- Logs carry IDs, the plan hash and counts only; never settings values or the approver's name.
- Tests that must not change: all existing tests. Assertions that may change: `tests/unit/test_core_models.py` builds `ExecutionPlan` and needs the new `mapping_sha256` field; `tests/unit/test_workspace_store.py` pins the schema version and rebuilds an old schema, so it learns about schema 9.

## Decisions made before starting

- Every operation in a plan writes (insert, update, upsert, delete), so a read-only environment refuses every plan. Production defaults to read-only (already true in the registry since INT-006); a production environment set to read-write can be planned, and its confirmation includes the alias so it is never approved by habit.
- A plan and its approvals are immutable. A changed request makes a new plan with a new ID; the old plan and its approval stay in the history.
- An approval covers one plan ID and its exact hash. Several approvals of the same plan are allowed and kept; any one that covers it is enough.
- The typed text is compared after trimming outer spaces; case matters for the alias and not for the hash characters.
- The environment is re-checked at approval and at the gate, so archiving it or setting it to read-only after approval stops the run (AC-24).

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/models.py
- src/dataloaderpp/core/plans.py
- src/dataloaderpp/application/plans/__init__.py
- src/dataloaderpp/application/plans/service.py
- src/dataloaderpp/infrastructure/workspace/state_migrations.py
- src/dataloaderpp/infrastructure/workspace/store.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_models.py
- tests/unit/test_workspace_store.py
- tests/plan_setup.py
- tests/unit/test_core_plans.py
- tests/unit/test_plan_service.py
- tests/unit/test_plan_store.py
- tests/security/test_write_requires_approval.py
- tests/security/test_production_read_only.py

## Departures

- `tests/unit/test_workspace_store.py`: the migration-8 check now asks for schema 8 or later rather than exactly 8, and the test that rebuilds a version-4 file also drops the two new tables. Neither changes what those tests prove.
- `tests/plan_setup.py` (new) holds the setup the three plan test files share.
- The gate returns the newest approval that covers the plan when there are several.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_plans.py` | request contract; confirmation phrase for sandbox and production; hash changes with each bound field and not with ID or time | module missing |
| `tests/unit/test_plan_service.py` | create, show, approve with the right and wrong phrase, archived or other-client environment, missing artifact, restart keeps plans and approvals | module missing |
| `tests/unit/test_plan_store.py` | schema 9 migration; rows never deleted or updated; round trip | store methods missing |
| `tests/security/test_write_requires_approval.py` | gate refuses with no approval, and after a change to artifact, mapping, settings, translation version, binding, profile, operation or API version | module missing |
| `tests/security/test_production_read_only.py` | production refuses plans by default; read-only refuses at create, approve and gate; read-write production needs the alias typed | module missing |

## Done when

- [x] Plan hash covers artifact, mapping, settings, translation version and binding (tests)
- [x] Approval bound to the hash; any change voids it (security test)
- [x] Production read-only by default; read-only refuses at create, approve and gate (security test)
- [x] Plans and approvals kept in `state.sqlite`, never deleted or updated, and survive a restart
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
