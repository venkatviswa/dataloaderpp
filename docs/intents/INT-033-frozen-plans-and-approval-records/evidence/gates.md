# INT-033 gate run

Code in one commit: f2d0bd6. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 2,210 passed, 2 skipped (111 new). mypy strict, ruff, import contracts, core branch coverage and the secret scan green; `core/plans.py` is at 100% and `application/plans/service.py` at 99% (the default clock) in the new tests. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-033 is listed in docs/delivery/ci-owed.md. Nothing here is platform-specific.

## Done when

- Plan hash covers artifact, mapping, settings, translation version and binding: `test_any_bound_field_changes_the_hash`, `test_artifact_checksum_changes_the_hash`, `test_translation_version_change_changes_the_hash` (`tests/unit/test_core_plans.py`).
- Approval bound to the hash; any change voids it: `tests/security/test_write_requires_approval.py` (no approval, each field changed after approval, another artifact, another environment, translation version, another plan's approval, an approval row with a wrong hash, typed shortcuts such as `yes` and `--yes`, a new plan needing its own approval).
- Production read-only by default; read-only refuses at create, approve and gate: `tests/security/test_production_read_only.py`, which also covers archived environment and client (AC-24) and the alias in a production confirmation.
- Plans and approvals kept in `state.sqlite`, never deleted or updated, and survive a restart: `tests/unit/test_plan_store.py`, `test_restart_keeps_plans_and_approvals`.
- Red run: `red-run.md` (5 modules missing, 13 model tests failing).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] CON-04 asks for "explicit policy and confirmation" for production writes. Policy is the environment's access policy (read-only by default since INT-006); the confirmation is the alias typed with the hash. The registry has no editor for the policy yet; that comes with the environment screens (INT-023), and the tests change it through the store.
- [Spec] "Unknown environment blocks strict-mode writes" (CON-04) needs verification results from INT-021 and INT-022; the gate will add that check when they exist.
- [Bugs] The gate rebuilds the hash before checking the environment, so a request naming another environment is `plan_changed`, not a lookup error.
- [Security] An approval row inserted by editing `state.sqlite` with the right hash would pass; signing approvals needs a key in the keyring (dependency not approved yet) and protects only against a local user who can already run the app. Noted in design.md.
- [Security] The log holds IDs, the hash, the operation and a settings count; the approver's name stays in `state.sqlite` for attribution.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
