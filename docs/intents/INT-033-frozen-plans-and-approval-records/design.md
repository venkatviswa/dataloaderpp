# INT-033 design

## Problem

Nothing may be written to Salesforce unless a person approved exactly what will run. "Exactly" has to survive time: between approval and run, the table, the mapping, the settings, the translation table or the target connection can change, and so can the environment's own status. Production must stay read-only unless someone chose otherwise.

## Options considered

| Option | For | Against |
|---|---|---|
| Approval as a flag on the plan row, updated in place | Simple | A changed plan keeps an old approval unless every write path remembers to clear it; history is lost |
| Immutable plans and approvals, approval bound to the plan hash, a gate that rebuilds the hash from current inputs | A change cannot carry an approval over; history stays; one gate for every write path | The caller must pass the current request at run time |
| Signed approvals (HMAC with a key in the keyring) | Detects an approval row forged by editing `state.sqlite` | Needs the keyring dependency, not approved yet; the threat is a local user who can already run the app |

## Chosen approach

Immutable plans and approvals in the workspace's `state.sqlite` (schema 9), with delete and update triggers. A plan is stored as its own canonical JSON next to its hash, and reading it back recomputes the hash; a row edited around the triggers is refused (`plan_integrity`).

`PlanRequest` carries everything bound into the hash except the artifact checksum, which the service reads from the workspace, so a caller cannot approve one file and load another. `ExecutionPlan` gains `mapping_sha256` and an optional `translation_version` (XREF-05; optional until INT-030).

Approval is a typed confirmation: the first 8 characters of the plan hash, and for a production environment set to read-write, the environment's alias, a space, then those characters (CON-04: production writes need explicit policy and confirmation). The hash part is compared in any case; the alias exactly. `ApprovalMethod` has only `ui` and `terminal`, so no flag or script can be an approval method; the `--yes` test belongs with the CLI in INT-045.

`require_approved` is the one gate before any write: rebuild the hash from the current request and the artifact's current checksum (any difference is `plan_changed`), re-check the target (same client, client, family and environment active, environment read-write), then find an approval covering the plan ID and hash (else `approval_mismatch`). The environment is checked again at approval for the same reasons (AC-24: archived nodes cannot launch new jobs).

## Boundaries

- Core holds the request, `freeze`, the phrase and the store protocol; the application service uses `WorkspaceService` and `RegistryService`; the store is injected. No new library.
- The log carries IDs, the hash, the operation and a settings count. The approver's name is kept in `state.sqlite` for attribution and never logged.
- Job states past Approved are INT-036; the CLI is INT-045.
