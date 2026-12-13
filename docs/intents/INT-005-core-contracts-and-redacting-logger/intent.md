# INT-005: Core contracts and redacting logger

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** §5.1, §5.2, §11.2, §13 Logging, CLI-08, REL-02, AC-17
- **ADRs touched:** none
- **Size:** one or two days part-time (three modules in `core`)
- **Status:** in progress
- **Mockup:** none

## Why

Every later intent passes datasets, artifacts, plans, jobs and approvals between layers, and every one of them logs. Typed contracts and a logger that cannot leak secrets or record values have to exist before the first command does, so no intent can add an unsafe shortcut (REL-02: no reduced-safety mode).

## Scope

- `src/dataloaderpp/core/models.py`: frozen Pydantic v2 models with `extra="forbid"` and input hidden from validation errors.
  - `Classification`: `RAW_RESTRICTED`, `DERIVED_RESTRICTED`, `MASKED_UNVERIFIED`, `MASKED_APPROVED` (§5.2).
  - `Dataset`, `Artifact` (SHA-256 checksum, schema hash, row count, optional parent artifact and step version).
  - `Operation` and `ExecutionPlan`: target org ID, environment, binding, profile, operation, API version, effective settings, artifact checksum, policy version; `plan_hash` is the SHA-256 of the plan's canonical JSON without its ID and creation time (§5.1, §11.5 settings are part of the hash).
  - `JobState`, the transition table from §11.2, and `Job` with counts only (no record values) and `transition()`.
  - `Approval` bound to a plan ID and plan hash, made in the UI or by a typed terminal confirmation, and `require_approval(plan, approval)`.
  - `new_id(prefix)` and the ID, org ID and API version formats.
- `src/dataloaderpp/core/errors.py`: `DataLoaderError` with a stable `code` and an author-written message; `ContractError` (field locations and error types only), `InvalidTransitionError`, `ApprovalMismatchError`; `parse_contract(model, data)` turns a Pydantic error into a `ContractError`.
- `src/dataloaderpp/core/redaction.py`:
  - `Redactor`: registered secret values and patterns (bearer and authorization headers, Salesforce session IDs, JWTs, `access_token`, `refresh_token`, `client_secret`, `password` and similar pairs) replaced with `[REDACTED]`.
  - `Safe`: marks a string the author has checked is not a record value; it is still scrubbed.
  - `RedactingFormatter`: one JSON line per record. Message arguments that are not numbers, booleans, enums or `Safe` become `[REDACTED]`; structured fields follow the same rule, and keys that name a secret are always redacted; an exception shows its type, its `code` and author message for `DataLoaderError`, and the frames (module, function, line), never its text.
  - `log_event(logger, level, event, **fields)` and `configure_logging(stream, redactor, level)`.
- `pyproject.toml` and `uv.lock`: Pydantic joins `[project] dependencies`; mypy loads the Pydantic plugin; ruff adds the `G` rules so a log call cannot build its message with an f-string, `%`, `+` or `.format`.
- Tests: `tests/unit/test_core_models.py`, `tests/unit/test_core_errors.py`, `tests/unit/test_core_redaction.py`, `tests/security/test_redaction_canary.py` and the planted-value list in `tests/security/_planted.py`.

## Out of scope

- Workspace, client, environment, binding and connection models: the registry (INT-006) and workspace store (INT-007).
- The log file location, owner-only permissions and retention (§5.4, §13): INT-007 with the platform folders.
- Recipe, mapping, policy and validation-run models: the intents that build them.
- Approval creation flows in the UI and terminal, and the `test_write_requires_approval.py` safety test: INT-033.
- Lineage IDs on rows (§5.2): INT-010 with import.
- Documented exit codes (CLI-07): INT-008 maps them from the error codes added here.

## Constraints

- `core` imports only the standard library and Pydantic (import-linter contract `core`).
- Synthetic values only; the planted values are made up and marked as such.
- Core branch coverage stays at 90% or more (gate).
- Tests that must not change: all of INT-001's, INT-002's and INT-003's. Assertions that may change, and why: none.

## Decisions made before starting

- Pydantic v2 is the contract library named in ARCHITECTURE.md's stack table; it is the first runtime dependency.
- Redaction is deny-by-default: a string reaches a log line only when the author marks it `Safe`, and even then registered secrets and patterns are scrubbed. Free text is never trusted (§13 Logging: no payloads, literals, auth headers, raw identifiers or exception bodies).
- Log lines are JSON, one per record, with a UTC timestamp, level, logger name, event, fields and an optional error block.
- `plan_hash` covers every field of the plan except `id` and `created_at`; settings are stored sorted, so their order never changes the hash.
- `Partial -> Draft` and `Failed -> Draft` stay in the table as drawn in §11.2; the retry plan itself is INT-036.
- Made while building (Dec 13, 2026), for review:
  - Secrets shorter than 6 characters are refused by `Redactor.register`, because scrubbing them would blank ordinary words.
  - For an `extra_forbidden` error the unexpected key is reported as `<extra>`, because the key name comes from the input.
  - Deny by type rather than an allowlist of field names: a string field passes only as `Safe` or as an ID made by `new_id`, so a record value logged under any name is redacted (see `design.md`).
  - `RedactingStreamHandler` replaces the standard failure report, which printed the raw record to stderr; the canary found it.
  - The two planted tokens that match the secret scanner's Salesforce patterns carry its `nosecret` line marker; no path is excluded from the scan.
  - Tests log through loggers outside the logging tree, because pytest's own capture handlers print records unredacted.

## Open questions

- None.

## Files that change

- pyproject.toml
- uv.lock
- src/dataloaderpp/core/*
- tests/unit/test_core_*.py
- tests/security/test_redaction_canary.py
- tests/security/_planted.py

## Departures

- None.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_core_models.py` | Models are frozen and reject unknown fields; bad checksum, org ID, API version or naive time is refused; plan hash ignores ID, time and settings order and changes with any other field; every §11.2 transition is allowed and every other refused; an approval covers only its own plan hash | `dataloaderpp.core.models` missing |
| `tests/unit/test_core_errors.py` | `parse_contract` returns the model or raises `ContractError` whose text and problems hold no input value; every error has a stable code | `dataloaderpp.core.errors` missing |
| `tests/unit/test_core_redaction.py` | Registered secrets and each pattern are scrubbed; plain string arguments and unsafe fields are redacted; `Safe` and numbers pass; secret-named keys are always redacted; exceptions show type and frames only; short secrets are refused | `dataloaderpp.core.redaction` missing |
| `tests/security/test_redaction_canary.py` | Every planted value logged every way (message, arguments, fields, exceptions, Pydantic errors, `Safe` with an embedded secret) is absent from stdout, stderr and the log stream | Redacting logger missing |

## Done when

- [ ] The five contracts, the job state table and the three typed errors exist in `core`, frozen and strict, with branch coverage of at least 90%
- [ ] The redaction canary passes with every planted value in `tests/security/_planted.py`, and none of them appears in stdout, stderr or the log stream
- [ ] Full gate green (`bash scripts/check.sh`) and the Windows and macOS gate job green
- [ ] Red run saved in `evidence/` and quoted in the report
- [ ] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated in the same commit
