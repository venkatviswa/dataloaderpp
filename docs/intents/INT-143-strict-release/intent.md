# INT-143: Strict release at load time

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** REL-03, CON-04, AC-06, AC-07, §8.4 rule 6, §8.7
- **ADRs touched:** none
- **Size:** one day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (the strict mode switch and its messages are part of INT-144)

## Why

Until now strict privacy mode had no setting and REL-03 refused every strict write. With
the privacy gate (INT-142) a masked table can be verified and approved, so a strict
workspace can now load, but only that table, and only to a sandbox.

## Scope

- Strict privacy mode is a setting on a client and on a workspace (registry migration 8);
  either one on makes the workspace strict (STO-04, the stricter wins).
  `RegistryService.set_client_strict_privacy` and `WorkspaceService.set_strict_privacy`
  set it; the CLI and the screens come in INT-145 and INT-144.
- `application/privacy/release.py`: `StrictReleaseService`
  - `check` refuses a strict load unless the target's current binding is a verified
    sandbox or scratch org (production, a Developer Edition org and an org that isn't
    verified are refused, CON-04), and the table is a masked table whose newest gate report
    is verified and approved, with the approval, the report, the record and the file on
    disk all giving the same checksum. A retry table cut from such a table (a chain of
    retry tables too) passes when every one of its rows is, unchanged, a row of the
    approved table (§8.7); a retry table fixed with a recipe has to be masked and gated
    again. Validate's clean rows of such a table, which Plan this load starts from
    (INT-088), pass the same way: same columns, every row an unchanged row of the approved
    table.
  - `check_mapping` refuses a reference field filled with record IDs from the source
    (§8.4 rule 6): a reference takes a parent's key (a lookup) or a matched user, and a
    record type or other ID can be a constant from the target org. A lookup whose key
    column was masked differently (strategy, token domain, namespace or key) from the same
    field of an approved parent table in the workspace is refused, since the keys won't
    meet.
  - `strict` answers Quick Load, which still refuses every strict workspace (QL-04).
- The workbench's own load runs in a strict workspace (Dec 26 follow-up). Plan this load
  and `dlpp plan create` go through `QuickLoadService` with `refuse_strict=False`, so the
  Quick Load tool keeps refusing while the workbench route, through check, plan, approval,
  start and retry, relies on these checks alone. No check was loosened. Venkat's decision
  (Dec 26): strict workspaces stay refused for production, also once production loads
  open with an acknowledgement. End-to-end tests with fakes plan an approved masked table's
  clean rows to a verified sandbox, and refuse an unmasked table, an unapproved one,
  production, a Developer Edition org and an unverified org
  (`tests/unit/test_strict_load_route.py`, `test_cli_plan_create_and_run.py`).
- `PlanService.create` and `require_approved` run `check`, so plan create, job start and
  every send (each adapter, each part, and a retry's new plan) pass it. `SendService`
  runs `check_mapping` while it builds the payload, before any request.
- The gate report now records each keyed field's token domain and the policy's namespace
  and key reference (a name, never the key), and `PrivacyGateService.released` gives the
  report that clears a table without needing the policy file.
- 3 new refusal codes (exit 11, privacy gate blocked).

## Constraints

- Logs and errors carry IDs, field names and codes, never a value.
- No new library.

## Out of scope

- Screens and CLI commands for strict mode and the gate (INT-144, INT-145).
- Comparing a lookup with a parent that isn't in the workspace as an approved masked table.
